<div align="center">

# AI-Phone-Debloater

**The Universal, Rootless Android Debloater & Bloatware Removal Engine**  
*Built for AI Coding Agents (Claude Code, ChatGPT, Cursor, Gemini) & Terminal Power Users.*

<br />

<p align="center">
  <a href="https://debloater.rovoxia.com">
    <img src="web/public/og-image.svg" alt="AI-Phone-Debloater Architecture & Safety Flow" width="100%" />
  </a>
</p>

[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg?style=flat-square)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-teal.svg?style=flat-square)](cli/src/debloat_engine.py)
[![Root: No Root Required](https://img.shields.io/badge/Root-100%25%20No%20Root-purple.svg?style=flat-square)](#technical-safety-architecture)
[![CI Status](https://github.com/Rovoxia/AI-Phone-Debloater/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Rovoxia/AI-Phone-Debloater/actions/workflows/ci.yml)
[![Curated Rules](https://img.shields.io/badge/Curated%20Rules-414%20Packages-orange.svg?style=flat-square)](cli/rules/)

<p align="center">
  <a href="https://debloater.rovoxia.com">🌐 Official Website</a> •
  <a href="#quickstart">⚡ Quickstart</a> •
  <a href="https://debloater.rovoxia.com/prompt.md">🤖 Master AI Prompt</a> •
  <a href="#safety-tiers">🛡️ Safety Tiers</a> •
  <a href="#oem-coverage-matrix">📱 OEM Coverage</a> •
  <a href="#comparison-matrix">📊 Comparison</a> •
  <a href="#frequently-asked-questions">❓ FAQ</a>
</p>

</div>

---

<a id="quick-facts--technical-summary"></a>
## 💡 Quick Facts & Technical Summary

Key technical facts and specifications:

| Question | Direct Answer & Technical Specification |
| :--- | :--- |
| **What is AI-Phone-Debloater?** | An open-source, rootless Android bloatware removal engine powered by Python stdlib and standard ADB commands. |
| **Is root required?** | **No root required.** Operates strictly via Android user-space permissions (`pm disable-user`, `pm uninstall -k`), for `User 0` unless you pass `--user N` to the CLI. |
| **Does it trip Samsung Knox or void warranty?** | It does not root the phone, unlock the bootloader, flash anything or write to the system partition. Whether that matters for Knox or for a warranty is for the manufacturer and the seller to say, so this project cannot promise how they treat a debloated phone. |
| **Do banking apps and Google Pay continue working?** | This project does not test Play Integrity results or individual banking apps, so it makes no promise about them. An app that depends on a package you disabled can stop working; if that happens, restore the package from the snapshot. |
| **Are package removals reversible?** | **They can be undone.** A timestamped JSON snapshot is written to `~/AiPhoneDebloater/backups/` before every disable or uninstall (unless `--no-backup` is passed), and `--restore` puts each package of a snapshot back. |
| **Can critical system packages be removed accidentally?** | **No.** The engine refuses every package on the protected list (Tier 4, `critical-do-not-touch.json`, loaded into `HARDCRITICAL_PACKAGES`), whatever flag or prompt is used: System UI, telephony, the keystore, the framework, stock home screens, phone and SMS apps, and each brand's own keyboard. |
| **What platforms are supported?** | Windows (PowerShell/CMD), macOS (Zsh/Bash), Linux (Bash), and Wireless ADB over Wi-Fi (wireless debugging needs Android 11 or newer). |

---

## 📌 Executive Summary

**AI-Phone-Debloater** is an open-source, rootless Android optimization engine designed to safely disable (freeze) and uninstall preloaded carrier bloatware, aggressive OEM surveillance daemons, and background telemetry services without root, an unlocked bootloader or any write to the system partition.

Unlike legacy debloating scripts that execute unvetted package removal commands blindly, AI-Phone-Debloater introduces a **4-Tier Safety Model**, a **sentinel blacklist of 153 Tier 4 critical packages**, and an **automatic JSON rollback snapshot manager**. It operates strictly in Android user-space (`User 0` unless you pass `--user N` to the CLI) with zero external pip dependencies — running entirely on Python's standard library and the official Android Debug Bridge (`adb`).

### 🚀 Key Benefits & Safeguards
- **⚡ Less Background Activity:** Disabling preinstalled apps stops their background services, which frees memory and reduces background battery and data use. The gain depends on the phone and on what was running; this project does not publish measurements.
- **🛡️ Snapshot & Restore:** Changes only the package state of one Android user (User 0 by default). The engine writes a snapshot before a disable or an uninstall (unless `--no-backup` is passed), `--restore` puts the packages back, and an uninstall keeps the app's data via the `-k` preservation flag.
- **🔒 No Root, No Bootloader Unlock:** The tool does not root the phone, unlock the bootloader, flash anything or write to the system partition. This project does not test Knox, warranty, Play Integrity or banking-app outcomes, so it makes no promise about them.

> [!WARNING]
> ### ⚠️ Safety & Best Practices Notice • `No Root Required`
> Uses safe per-user commands (`disable-user` / `uninstall -k`, for User 0 unless you pass `--user N` to the CLI) with the protected (Tier 4) packages hard-blocked. Because OEM skins vary, Tier 2/3 removal may disrupt dependent features. **Always back up important photos, chats, and data before modifying packages.**

---

## 🧭 Navigation

- [💡 Quick Facts & Technical Summary](#quick-facts--technical-summary)
- [⚡ Quickstart: 4 Ways to Debloat](#quickstart)
  - [Option A: 1-Click Master AI Agent Prompt](#option-a-1-click-master-ai-agent-prompt-recommended)
  - [Option B: Zero-Git Single-Command Runners](#option-b-zero-git-single-command-runners)
  - [Option C: Interactive Local CLI & Wireless ADB](#option-c-interactive-local-cli--wireless-adb)
  - [Option D: WebApp Workspace (In-Browser ADB)](#option-d-webapp-workspace-in-browser-adb)
- [🛡️ 4-Tier Safety Model](#safety-tiers)
- [📊 Comparison Matrix](#comparison-matrix)
- [📱 OEM Coverage Matrix](#oem-coverage-matrix)
- [🔬 Technical Safety Architecture](#technical-safety-architecture)
- [💻 CLI Engine Command Reference](#cli-engine-command-reference)
- [🔄 Rollback & Disaster Recovery](#rollback-disaster-recovery)
- [❓ Frequently Asked Questions](#frequently-asked-questions)
- [🤝 Contributing & Community](#contributing-community)

More documents: [QUICKSTART.md](QUICKSTART.md) (the short way to a first run), [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md), [SECURITY.md](SECURITY.md) (how to report a vulnerability), [ROADMAP.md](ROADMAP.md) and [CHANGELOG.md](CHANGELOG.md).

---

<a id="quickstart"></a>
## ⚡ Quickstart: 4 Ways to Debloat

Choose the debloating workflow that matches your preferred environment:

### Option A: 1-Click Master AI Agent Prompt (Recommended)

Feed our canonical debloating prompt directly into **Claude Code CLI**, **ChatGPT**, **Cursor**, **Gemini**, or **Cline**. The AI agent will auto-detect your device, cross-reference installed packages against OEM databases, simulate changes via a dry-run report, and safely apply debloating rules with your confirmation.

<p align="left">
  <a href="https://debloater.rovoxia.com/prompt.md">
    <img src="https://img.shields.io/badge/📋_Click_Here_to_Get_Prompt-Open_Raw_AI_Prompt-10b981?style=for-the-badge&logo=markdown&logoColor=white" alt="Click Here to Get Prompt" height="38" />
  </a>
</p>

The same prompt is served as an installable skill file at [debloater.rovoxia.com/skill.md](https://debloater.rovoxia.com/skill.md): save it as `ai-phone-debloater/SKILL.md` in your agent's skills folder.

---

### Option B: Zero-Git Single-Command Runners

Run the debloat engine immediately without cloning the git repository or configuring manual PATH variables:

#### Windows (PowerShell 5.1 / 7+)
```powershell
irm https://debloater.rovoxia.com/run.ps1 | iex
```

#### macOS / Linux (Bash / Zsh)
```bash
curl -fsSL https://debloater.rovoxia.com/run.sh | bash
```

Each of the two commands downloads the tool again at every start. When the download fails or cannot be unpacked and a complete copy is installed, the command warns and starts that copy as it is, without an update. To start the installed copy yourself, also with options, run its launcher: `bash ~/.ai-phone-debloater/bin/debloat.sh --help` on macOS and Linux, `& "$HOME\.ai-phone-debloater\bin\debloat.bat" --help` in Windows PowerShell. The commands in this README that start with `python cli/src/debloat_engine.py` are for a clone of the repository: after the one-line install, write the launcher in its place. The flags are the same.

On macOS and Linux the one-line command takes options too, behind `bash -s --`: `curl -fsSL https://debloater.rovoxia.com/run.sh | bash -s -- --tier 1 --dry-run`. `irm ... | iex` takes no options.

*What this does:* Downloads the lightweight engine into `$HOME/.ai-phone-debloater`, verifies Python 3.11+, checks ADB connectivity, and launches the interactive terminal menu. Without Python 3.11 or newer, the launcher asks before it installs Python; where it cannot ask, it installs nothing and ends with exit code `1`. When the CLI finds no adb, it downloads Android platform-tools (Windows, macOS, x86-64 Linux) from `dl.google.com` into `$HOME/.ai-phone-debloater/tools`. To forbid the download, run `export AI_PHONE_DEBLOATER_FETCH_ADB=0` first (in PowerShell: `$env:AI_PHONE_DEBLOATER_FETCH_ADB = "0"`).

*Remove the tool:* Before you delete `~/.ai-phone-debloater`, do two things. Stop the adb server, which the tool starts and does not stop: `adb kill-server`, or `~/.ai-phone-debloater/tools/platform-tools/adb kill-server` when the tool downloaded adb (in PowerShell: `& "$HOME\.ai-phone-debloater\tools\platform-tools\adb.exe" kill-server`). And if the folder holds a `backups` folder, move its files into `~/AiPhoneDebloater/backups`: an older version saved its snapshots there, and `--restore` still reads them. After that you can delete `~/.ai-phone-debloater`. A Python that the launcher installed is not in that folder and stays. Keep `~/AiPhoneDebloater/backups` while packages are still disabled or uninstalled, because `--restore` reads the snapshots there. The snapshots, the scan exports, `known_devices.json` and the diagnostic reports in `~/AiPhoneDebloater` hold the phone's serial number. The one-click bridge commands of Option D install the same folder. The web app itself installs nothing: what it keeps is in the browser (see **Snapshots** under Option D).

---

### Option C: Interactive Local CLI & Wireless ADB

Clone the repository locally and run the cross-platform launcher:

```bash
# 1. Clone the repository
git clone https://github.com/Rovoxia/AI-Phone-Debloater.git
cd AI-Phone-Debloater

# 2. Launch the Interactive Dashboard
# On Windows:
cli\bin\debloat.bat

# On macOS / Linux:
bash cli/bin/debloat.sh
```

#### 📶 Wireless ADB Mode (No USB Cable Required)
Connect your phone and PC to the same Wi-Fi network, enable **Wireless Debugging** in Developer Options, and pair the phone with the PC first: run `python cli/src/debloat_engine.py --qr-pair`, or pair in the interactive menu. With no phone attached the tool opens the connection menu first: there `2` pairs with a QR code, and `3`, then `2` pairs with the 6-digit code. In the main menu press `w`. Then give `--wireless` the address that the main Wireless Debugging screen shows under **IP address & Port**, not the address from the pairing dialog. Add an action such as `--scan`: without one, the command opens the interactive menu on that phone, and where there is no terminal it is wrong usage.
```bash
python cli/src/debloat_engine.py --wireless <IP>:<PORT> --scan
```
*(On Android 11+ the engine can also discover wireless debugging endpoints via mDNS and list them for you to choose; pairing still requires the pairing code or a QR code via `--qr-pair`. The QR code needs the mDNS discovery of adb: when adb reports none, `--qr-pair` prints no code and ends with an error that names the pairing code).*

---

### Option D: WebApp Workspace (In-Browser ADB)

Audit and debloat your phone visually directly inside your browser at **[debloater.rovoxia.com/app](https://debloater.rovoxia.com/app)**:
- **Direct WebUSB (Chrome, Edge, Brave, Opera):** Plug the phone in and choose **Connect over USB**. Choose the phone in the browser's device dialog, then tap Allow on the phone's USB debugging prompt. If an adb server runs on the computer, it holds the USB connection: stop it with `adb kill-server`, or use the bridge.
- **1-Click Local ADB Bridge (All Browsers & OS):** Single-command setup that starts a lightweight bridge and auto-opens the workspace:
  - **Windows (PowerShell 5.1+):**
    ```powershell
    irm https://debloater.rovoxia.com/bridge.ps1 | iex
    ```
  - **macOS / Linux (Bash / Zsh):**
    ```bash
    curl -fsSL https://debloater.rovoxia.com/bridge.sh | bash
    ```
  - Each command stops when a bridge is already running on this computer. As under Option B, the launcher asks before it installs Python, and the bridge downloads Android platform-tools when it finds no adb.
- **Package table:** The page lists every package of the phone with its tier and status. It opens on the filter **Bloat found**, which shows the Tier 1 to 3 packages that are still enabled, or on **All** when the phone cannot say which packages are installed. The bloat tile of the device panel has a button that clears the other filters and shows those packages. **Select the N shown** selects the Tier 1 packages shown that the chosen action would change, or those of Tier 2 or Tier 3 while that tier's filter is chosen. **Export CSV** downloads the package list that the filters show. **Go to the action for the selection** moves the keyboard focus to the action list of the bottom bar. **Next** and **Previous** show a page from its first row.
- **Freeze, Uninstall and Restore:** **Freeze** runs `pm disable-user --user 0`, and **Uninstall** runs `pm uninstall -k --user 0`. **Restore** installs the package for user 0 again and enables it. From a row or for the selected packages, each of the three opens a confirmation dialog that lists each package with its app name. A row's Freeze is switched off on a package that is already disabled or uninstalled, and its Uninstall on one that is already uninstalled, because neither would change anything. A run of several packages leaves such packages out and says how many. For a Freeze or an Uninstall the dialog also says what stops working, when the package's rule says so. Before a Freeze or an Uninstall the page saves a snapshot in the browser. If it cannot save it, it changes nothing. A Restore saves no snapshot, so a browser that cannot save one does not stop it. The web app has no dry-run mode; for a dry run, use the CLI's `--dry-run` flag.
- **Three checks before a Freeze or an Uninstall:** Over WebUSB the page makes them itself. Through the bridge the bridge makes them.
  - **Apps in use:** The check asks the phone for its home screen, keyboard, phone app and SMS app, and skips those. Without a full answer, or with an answer that names no app at all, the run changes nothing. Over WebUSB the page says "Could not ask the phone which apps are in use (home screen, keyboard, phone app, SMS app). Nothing was changed." Through the bridge it shows the bridge's error, which starts with "cannot tell which apps are in use, nothing changed".
  - **System apps:** The page offers Uninstall only for a system app. Any other package has the tag "Not a system app" and can be frozen. The confirmation of a Freeze shows the tag on such a package too. If the phone does not say which apps are system apps, the page shows the tag on no package and switches Uninstall off. It does the same on a phone that reports Android 7.1 or older (an SDK level below 26), which has no command that puts an uninstalled app back. Through the local bridge, a package list that adb could not read is an error: the page does not open the phone and shows the bridge's message.
  - **Early stop:** A run stops when the phone is no longer reachable or refuses to uninstall system apps (reported for Android 17). In the **Activity log**, the packages after that point read "Not attempted: the run stopped." A run through the bridge also stops when the bridge is stopped with Ctrl+C in its terminal window: the bridge starts no further package and waits up to 35 seconds for the run to end and to send its answer. A package that the stop cut off reads as failed, with the note that it may or may not have been changed. Ctrl+C ends the adb command in hand as well. After such a command the bridge waits up to one second until it has seen the stop, so that the run starts no package after it. The bridge ignores a second Ctrl+C during the stop. This was tried on Linux only, with a stand-in program in place of adb and the phone: whether a real adb command ends at Ctrl+C in the same way was not run. For Windows and macOS it was read in the code: the stop was not run there. On Linux and macOS a `kill` of the bridge process alone ends no adb command, and on every system neither does a Ctrl+C in the instant between two adb commands. The bridge can see such a stop up to half a second late. Until then the run can still start further packages, and the bridge reports the result of each. On Windows, as the code reads, ending the bridge process in another way than Ctrl+C (Task Manager, `Stop-Process`, `taskkill /F`) ends it at once, like the closing of its terminal window: the page gets no answer. The bridge does not handle the closing of its terminal window in this way.
- **Older bridge:** Through a bridge that does not report the capability `execute.guards`, the page switches Freeze and Uninstall off and keeps Restore. Without `packages.system`, it switches Uninstall off. A note above the table says how to update the bridge: stop it (Ctrl+C in its terminal window), then run the one-click command again.
- **Run progress:** Over WebUSB the status line counts the packages of a run as it goes, and **Stop** ends the run after the package in progress. Through the bridge the page says that the run is in progress and shows the results when the bridge answers. The **Activity log** has a line with the result of each package. A package that failed or was skipped keeps a note with the reason on its row until the next run or until the page reads the package lists again. Both stay selected.
- **Lost connection:** When the USB cable of a WebUSB phone comes out, the phone stays open, and the page switches Freeze, Uninstall and Restore off. When you plug the same phone in again, the page connects to it again and reads its package lists again. If a device of another model answers under the same serial number, the page closes the package list. Through the bridge the page reads the package lists again when the phone is back, after a run that ended with an error, and when the bridge was started again. The page keeps the selection and starts no operation by itself.
- **Snapshots:** The page keeps its snapshots in the browser (local storage). It keeps the `50` it saved or imported last. A snapshot names its phone by manufacturer, model and the serial number that the page shows for it. One that the page saves through a bridge that reports the phone's hardware serial holds that serial too, also over Wi-Fi. Over WebUSB the browser also keeps the adb key that the phone was asked to allow. Download the snapshots that you still need before you clear the site data of the browser. Through the bridge, the bridge also writes its own snapshot file to `~/AiPhoneDebloater/backups/` before a Freeze or an Uninstall. In the **Snapshots** dialog, each snapshot shows the local time at which it was saved, the action it was saved before and the number of its packages; **Package names** lists them. **Restore** puts the packages of a snapshot back for user 0 and enables them. A package that was already disabled before the snapshot is put back but not enabled; if the run uninstalled it, Android can bring it back enabled, and the page then reads the package lists again to show its state. On Android 7.1 or older, Restore only enables, and such a package is left as it is. That Restore starts without the confirmation dialog and saves no snapshot; the page asks first only when it does not know the snapshot as the connected phone's. It knows a snapshot by the hardware serial and the model when the snapshot and the bridge both name a hardware serial, on a cable and over Wi-Fi alike; an emulator's hardware serial does not count. Else it knows a snapshot by the serial number that the page shows for the phone. Through the bridge over Wi-Fi that is the phone's network address or mDNS name, so the page can also ask about a snapshot of the same phone. The question names both models and the two serials that were compared. A snapshot that names no serial number gets no question. **Download JSON** saves a snapshot as a file. **Delete** removes a snapshot from the browser; the page asks first. **Import JSON** reads snapshot files of the web app, of the CLI and of the bridge. It refuses a scan export and a snapshot of an Android user other than 0.
- **Setup help:** **How to turn on USB debugging** lists the steps. For a brand whose rule file has setup steps, the page adds them and chooses the brand from the phone's manufacturer name when it knows it. A browser on a phone or tablet gets a note that the tool runs on a computer.

In the web app, the three checks, Stop and the reconnect were tried on a simulated phone only: they are not yet confirmed on a real phone.

#### 🔑 Bridge session token
The bridge listens on `127.0.0.1:53123`, accepts only a loopback `Host` and allowlisted web origins, and requires a per-session token on every route except `GET /health`. Requests without a matching `X-Bridge-Token` header get `401`.
- The one-click scripts generate a fresh random token per run, pass it to the bridge in `AIPD_BRIDGE_TOKEN`, and open `https://debloater.rovoxia.com/app?bridge=1#token=<token>`. The token sits in the URL fragment, which browsers do not send to servers; the web app moves it to `sessionStorage` and removes it from the address bar.
- If you start the bridge yourself (`python cli/src/bridge_server.py` or `python cli/src/debloat_engine.py --bridge`), it generates a token and prints the URL to open. If the web app asks for a token, paste that URL. Treat it as a password for that session. Both commands take `--adb-path`. Started this way, the bridge downloads no platform-tools unless `AI_PHONE_DEBLOATER_FETCH_ADB` is `1`: without adb it still starts and says so. With `--port` it listens on another port, which only direct callers can use: the web app connects only to port 53123.
- To set your own token, `AIPD_BRIDGE_TOKEN` must be at least 16 characters from `A-Z a-z 0-9 . _ ~ -`.
- For `npm run dev`, allow the dev origin: `python cli/src/bridge_server.py --allow-origin http://localhost:4321` (repeatable; also works with `--bridge`).
- Direct callers send the header:
  ```bash
  curl -H "X-Bridge-Token: <token>" http://127.0.0.1:53123/devices
  ```

#### 📶 Pair over Wi-Fi from the web app

With the local bridge running, open the URL it prints (or choose **Connect to the local bridge** on `/app`). The page contacts 127.0.0.1 only after you choose the bridge; your browser may then ask whether the page may reach other apps on this device, and the answer has to be Allow. The page keeps the device list up to date by itself, so a phone plugged in or authorized later appears without a reload, and several devices are offered as a list to choose from.

Wi-Fi needs Android 11 or newer, Wireless debugging turned on, and the phone on the same Wi-Fi network as the computer. Choose **Pair over Wi-Fi with a QR code**, then on the phone go to Settings > Developer options > Wireless debugging > Pair device with QR code and scan the code on screen. The code is valid for two minutes and for one pairing only; closing the dialog cancels it. The QR code needs the mDNS discovery of adb on the computer: when adb reports none, the page shows no code and shows the bridge's message, which says to pair with the six-digit code instead. The code never leaves your machine: the browser gets it from the bridge on 127.0.0.1, using the session token. Under **Connect over Wi-Fi** the page can also pair with the six-digit pairing code, connect to an already paired phone by IP address and port, and list the phones adb finds on the network. Through a bridge that reports no `api` level in `GET /health`, the page offers the QR code only and says how to update the bridge. The bridge pairs and connects through the adb on your computer, and the phone then opens in the app like a USB device.

---

<a id="safety-tiers"></a><a id="4-tier-safety-model"></a>
## 🛡️ 4-Tier Safety Model

Every package that has a rule in AI-Phone-Debloater is classified strictly into one of four safety tiers:

| Tier | Category | Description | Typical Packages | Risk Level |
| :---: | :--- | :--- | :--- | :---: |
| **Tier 1** | **Safe Bloat** *(Default)* | 170 rules: carrier apps, preloaded partner apps, Google TV, Google News, Google Podcasts and Google Fit, OEM ad daemons, telemetry, plus OEM extras like Bixby, AR Emoji/AR Zone and game hubs. | `com.miui.msa.global`<br>`com.facebook.katana`<br>`com.amazon.appmanager`<br>`com.netflix.partner.activation` | 🟢 **Lowest Risk**<br>(Suitable for most users) |
| **Tier 2** | **Advanced Debloat** | 84 rules: optional features some people use: wallets/Samsung Pass, DeX, Link to Windows, theme stores, Android Auto, Digital Wellbeing, accessibility, OEM accounts/cloud, stock notes/recorder/file apps. | `com.samsung.android.spay`<br>`com.heytap.cloud`<br>`com.miui.notes`<br>`com.google.android.apps.wellbeing` | 🟡 **Low Risk**<br>(Review feature usage) |
| **Tier 3** | **Extreme Debloat** | 7 rules: packages whose loss also reaches people who never open them, such as the Transsion OTA updater (no system updates while it is off), Galaxy Store (Samsung Wallet stops working without it) and Pixel Device Health Services (battery time estimates stop). | `com.transsion.otaupdate`<br>`com.sec.android.app.samsungapps`<br>`com.google.android.apps.turbo`<br>`com.samsung.android.app.routines` | 🟠 **Moderate Risk**<br>(Read what each one breaks) |
| **Tier 4** | **Critical Core** *(Sentinel)* | 153 packages: Android framework, telephony, keystore, package installer and Google Play services, plus stock home screens (launchers), phone, SMS and contacts apps and each brand's own keyboard. Also time zone packages (Android, Samsung, Motorola), Samsung Payment Services (`com.samsung.android.kgclient`), and Xiaomi's Security apps and Find Device. | `android`<br>`com.android.systemui`<br>`com.android.phone`<br>`com.android.packageinstaller` | 🔴 **HARD-BLOCKED**<br>(Never touched) |

> [!WARNING]
> ### ⚠️ Safety & Best Practices Notice • `No Root Required`
> Uses safe per-user commands (`disable-user` / `uninstall -k`, for User 0 unless you pass `--user N` to the CLI) with the protected (Tier 4) packages hard-blocked. Because OEM skins vary, Tier 2/3 removal may disrupt dependent features. **Always back up important photos, chats, and data before modifying packages.**

### ⚙️ How Safety Tiers Work (Engine Decision Pipeline)

1. **Inviolable Core Sentinel (Tier 4 Guardrail)**  
   The engine starts by loading the protected packages from `cli/rules/critical-do-not-touch.json`, and refuses to scan or debloat without that file. Any package on the list (`com.android.systemui`, the telephony stack, the keystore, stock home screens, each brand's own keyboard) is **permanently blocked**: no argument or AI prompt can disable or uninstall it. Before each disable or uninstall, also in a dry run, the engine asks the phone which app is its home screen, keyboard, phone app and SMS app, and skips those too, on every brand. This covers a launcher or keyboard that is not on the list, such as a third-party keyboard that the brand preloads or one that you installed. If the phone gives no full answer, the engine changes nothing and the run ends with an error. If the answer names no app for one of the four, only the list applies to that one. An answer that names no app at all counts as no answer.

2. **OEM Skin Auto-Discovery & Dynamic Rules**  
   The engine reads the phone's manufacturer over ADB (`ro.product.manufacturer`) and loads the matching OEM rulebook (`samsung-oneui.json`, `xiaomi-miui-hyperos.json`, `google-pixel.json`, etc.) alongside `universal-safe-to-remove.json`. OnePlus, Oppo and Realme phones load both `oneplus-oxygenos.json` and `bbk-oppo-vivo-realme.json`; Vivo and iQOO phones load the BBK file; Honor phones load `huawei-emui.json`; Redmi and POCO phones load the Xiaomi file. A brand without a rulebook gets the universal rules only, and so does a phone that reports no manufacturer. The engine prints a warning in both cases; `--manufacturer BRAND` (for example `--manufacturer samsung`) loads the rulebook of that brand.

3. **Classification & Targeted Debloat**  
   - **`--tier 1` (Safe Bloat):** Recommended default. Disables carrier apps, partner bloat (Facebook, Netflix, Microsoft), Google TV, Google News, Google Podcasts and Google Fit, ad daemons, telemetry and OEM extras such as Bixby and AR Emoji.
   - **`--tier 2` (Advanced):** Disables optional OEM and Google features (wallets, Samsung Pass, DeX, Link to Windows, theme stores, Digital Wellbeing, OEM accounts/cloud, stock utilities). Safe if you don't use those features.
   - **`--tier 3` (Extreme):** Disables packages whose loss also reaches people who never open them, for example the Transsion OTA updater (no system updates while it is off), Galaxy Store (Samsung Wallet needs it) and Modes and Routines. Stock home screens, phone, SMS and contacts apps and each brand's own keyboard are Tier 4 and never touched.

4. **Dry-Run Simulation Before Execution**  
   Run `python cli/src/debloat_engine.py --tier 1 --dry-run` to see the plan before anything changes. It prints the tier counts for your phone, then the packages the run would change: each with its app name and, when its rule has one, a sentence about what stops working. A package that is skipped as protected is listed with the reason. No snapshot is written and nothing on the phone changes.

5. **Automated Rollback Snapshot & Reversible State**  
   Before a disable or an uninstall (unless `--no-backup` is passed), an automated timestamped JSON snapshot (`~/AiPhoneDebloater/backups/snapshot_<model>_<timestamp>.json`) is saved in your user home directory; if it cannot be written, or the phone's package lists do not hold every package of the plan, nothing is changed. Debloat commands use `disable-user` or `uninstall -k` (which preserves user application data in `/data/user/0/`), and `--restore <SNAPSHOT>` puts each package of the snapshot back. A run stops at once when the phone is no longer reachable or refuses to uninstall system apps (reported for Android 17): the packages after that point are reported as not attempted. When the phone refuses the first uninstall of a run, that run has changed nothing, so the engine removes its snapshot.

---

<a id="comparison-matrix"></a>
## 📊 Comparison Matrix

How AI-Phone-Debloater compares against traditional Android debloating solutions:

| Feature / Capability | AI-Phone-Debloater | UAD-ng | ADB AppControl | Shizuku Based Tools | Manual ADB Shell |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **AI Agent Native Integration** (Claude, Cursor, GPT) | ✅ **First-Class** | ❌ No | ❌ No | ❌ No | ❌ No |
| **Zero-Git Single-Command Runners** (`run.ps1`/`run.sh`) | ✅ **Yes** | ❌ No | ❌ No | ❌ No | ❌ No |
| **Python Standard Library Only** (0 pip install) | ✅ **Yes** | ❌ Rust binary | ❌ .NET binary | ❌ Android APK | ⚠️ Shell syntax |
| **Protected Core Blacklist** (Tier 4) | ✅ **Inviolable** | ⚠️ Community list | ⚠️ Basic | ⚠️ None | ❌ None |
| **Automated JSON Rollback Snapshots** | ✅ **Automatic** | ⚠️ Partial | ⚠️ Paid edition | ❌ No | ❌ Manual |
| **Root Required?** | ❌ **No Root** | ❌ No Root | ❌ No Root | ❌ No Root | ❌ No Root |
| **Cross-Platform Support** (Windows, macOS, Linux) | ✅ **Native** | ✅ Native | ❌ Windows only | 📱 On-device | ✅ Native |
| **Open Source License** | ✅ **MIT** | ✅ GPL-3.0 | ❌ Closed Source | ✅ Apache-2.0 | 🌐 N/A |

---

<a id="oem-coverage-matrix"></a>
## 📱 OEM Coverage Matrix

Curated rule databases located in `cli/rules/` cover the major Android OEM skins, plus one file of protected (Tier 4) packages. The first column names the phone brands that load each file:

| Manufacturer | System Skin | Rule Database File | Packages | Targeted Services |
| :--- | :--- | :--- | :---: | :--- |
| **Samsung** | One UI 1.0 – 6.1+ | [`samsung-oneui.json`](cli/rules/samsung-oneui.json) | 44 | Bixby, AR Zone, Game Optimizing Service (GOS), Knox Analytics, Link to Windows, Samsung Free. |
| **Xiaomi / POCO / Redmi** | HyperOS & MIUI 10 – 14 | [`xiaomi-miui-hyperos.json`](cli/rules/xiaomi-miui-hyperos.json) | 27 | MSA Ad Service, Joyose daemon, Mi Pay, GetApps store, Analytics, Hybrid Accessory, Mi Browser. |
| **Google** | Pixel Experience | [`google-pixel.json`](cli/rules/google-pixel.json) | 8 | Pixel Tips, Now Playing (Pixel Ambient Services), Pixel Live Wallpapers, Google Wallpapers, Personal Safety, Pixel Recorder, Device Health Services. |
| **OnePlus / Oppo / Realme** | OxygenOS & ColorOS Base | [`oneplus-oxygenos.json`](cli/rules/oneplus-oxygenos.json) | 19 | HeyTap Cloud, OPBugreport, Membership services, LogKit, OnePlus Diagnostics, Red Cable Club promo daemons. |
| **Oppo / Realme / OnePlus / Vivo / iQOO** | ColorOS, Funtouch, Realme UI | [`bbk-oppo-vivo-realme.json`](cli/rules/bbk-oppo-vivo-realme.json) | 21 | App Market, Game Space overlay, Jovi voice services, V-Appstore, Theme Store. |
| **Motorola** | My UX & Hello UI | [`motorola.json`](cli/rules/motorola.json) | 15 | Moto Display, Moto Gametime, Moto Family Space, FM Radio, Lenovo diagnostic telemetry. |
| **Transsion** | Tecno HiOS, Infinix XOS, itel | [`transsion-tecno-infinix.json`](cli/rules/transsion-tecno-infinix.json) | 29 | Palm Store, Carlcare, AHA Games, Phone Master, Transsion Ads Framework. |
| **Huawei / Honor** | EMUI | [`huawei-emui.json`](cli/rules/huawei-emui.json) | 3 | Huawei AllShare, Huawei Push Service, Huawei AI Voice Assistant. |
| **Universal (All OEMs)** | Cross-Carrier & Preloads | [`universal-safe-to-remove.json`](cli/rules/universal-safe-to-remove.json) | 95 | Facebook AppManager / Installer, Microsoft OneDrive / Link, Netflix Activation, Google Partner Setup, Google's own apps (Google TV, YouTube Music, Google Drive, Google Wallet, Android Auto, Digital Wellbeing). |
| **Critical Core (Sentinel)** | Tier 4 — never touched | [`critical-do-not-touch.json`](cli/rules/critical-do-not-touch.json) | 153 | Android framework, telephony, keystore, package installer, stock home screens, phone and SMS apps, each brand's own keyboard, time zone packages, Samsung Payment Services (`com.samsung.android.kgclient`), Xiaomi's Security apps and Find Device — hard-blocked. |

**Total:** 414 unique packages across 10 rule databases (261 removable bloat + 153 Tier 4 critical hard-blocked).

---

<a id="technical-safety-architecture"></a>
## 🔬 Technical Safety Architecture

### 1. Rootless User 0 Execution
Android isolates user application registrations from the base system image. When AI-Phone-Debloater disables or uninstalls a package, it runs:
```bash
adb shell pm disable-user --user 0 <package_name>
# or
adb shell pm uninstall -k --user 0 <package_name>
```
With `--user N`, the CLI runs these commands for that Android user instead of user 0.

### 2. Physical Partitions Remain Untouched (`dm-verity` Intact)
Modern Android devices store system APKs inside read-only partitions (`/system`, `/product`, `/vendor`, `/system_ext`) protected by **dm-verity** (kernel-level cryptographic verification). Modifying these partitions requires bootloader unlocking and trips safety hashes. AI-Phone-Debloater **never** modifies `/system`. It only alters the application registration database for one Android user (User 0 unless you pass `--user N` to the CLI), ensuring bootloader integrity remains untouched.

### 3. Application Data Directory Preservation (`-k` Flag)
When executing uninstalls, the `-k` parameter instructs Android's Package Manager to preserve the app's private data directory located in `/data/user/0/<package_name>/`. If an application is re-installed or re-enabled later, accounts, local preferences, and session tokens are preserved.

### 4. Code-Level Sentinel Blacklist
The core engine enforces the protected list loaded from `cli/rules/critical-do-not-touch.json`. Even if an AI agent, custom rule, or user argument commands the removal of packages such as `com.android.systemui` or `com.android.phone`, the engine **intercepts and aborts** the action immediately before execution. The local bridge applies the same checks to changes that the web app makes through it. The web app locks the same packages in its table: a Tier 4 package cannot be selected, and its Freeze and Uninstall are switched off.

---

<a id="cli-engine-command-reference"></a>
## 💻 CLI Engine Command Reference

The core engine is located at `cli/src/debloat_engine.py` and supports full non-interactive automation. Where the command `python` is missing, as on macOS, Debian and Ubuntu without extra packages, write `python3`, or use the launcher: it takes the same flags.

```bash
# Scan the connected device: tier counts and the Tier 1-3 packages (add --verbose to list every package)
python cli/src/debloat_engine.py --scan

# Export scan results to JSON: every package, with the phone's serial number
python cli/src/debloat_engine.py --scan --export-json scan.json

# Export scan results to CSV, one row per package, for an inventory or a spreadsheet
python cli/src/debloat_engine.py --scan --export-csv device_inventory.csv

# Write the device profile for an AI assistant as Markdown (no serial number)
python cli/src/debloat_engine.py --export-ai device-profile.md

# Scan only the rules of one category (repeatable; also with --tier and --pick)
python cli/src/debloat_engine.py --scan --category telemetry

# Run dry-run simulation for Tier 1 bloat (read-only, no modifications)
python cli/src/debloat_engine.py --tier 1 --dry-run

# Disable the Tier 1 packages (the default and recommended action)
python cli/src/debloat_engine.py --tier 1 --action disable

# Execute safe uninstallation for Tier 1 packages (keeps app data via -k)
python cli/src/debloat_engine.py --tier 1 --action uninstall

# Non-interactive script mode (bypasses terminal confirmation)
python cli/src/debloat_engine.py --tier 1 --action disable --yes

# Write a JSON report of the run, also when the run fails
python cli/src/debloat_engine.py --tier 1 --action disable --yes --report-json run-report.json

# After a change, restart the phone and wait until it has started (USB only)
python cli/src/debloat_engine.py --tier 1 --action disable --reboot-check

# Scan a phone over Wireless ADB. Pair it first (--qr-pair, or w in the main menu of the interactive mode).
# <IP>:<PORT> is the address under "IP address & Port" on the phone's Wireless Debugging screen
python cli/src/debloat_engine.py --wireless <IP>:<PORT> --scan

# Target specific device when multiple phones are connected (--serial takes the name that "adb devices" lists, whatever the connection)
python cli/src/debloat_engine.py --serial R58M123456X --tier 1 --action disable

# Preview one named package (repeatable; with --tier, only if it is in that tier)
python cli/src/debloat_engine.py --package com.facebook.katana --dry-run

# Take the package names from a file: one per line, or a snapshot (JSON)
python cli/src/debloat_engine.py --packages-from my-packages.txt --dry-run

# Leave a package alone in this run (repeatable)
python cli/src/debloat_engine.py --tier 1 --exclude com.facebook.katana --dry-run

# Choose packages from a checklist in the terminal (add --tier N to list one tier)
python cli/src/debloat_engine.py --pick --dry-run

# Act on another Android user, e.g. a work profile (default: 0)
python cli/src/debloat_engine.py --tier 1 --user 10 --dry-run

# List backup snapshots, newest first (no phone needed)
python cli/src/debloat_engine.py --list-snapshots

# Restore the newest snapshot of the connected phone
python cli/src/debloat_engine.py --restore

# Restore the packages of a specific snapshot
python cli/src/debloat_engine.py --restore snapshot_SM-S911B_20261101_120000.json

# Restore only one package of that snapshot (repeatable)
python cli/src/debloat_engine.py --restore snapshot_SM-S911B_20261101_120000.json --package com.samsung.android.app.tips

# Bring a package back directly, without a snapshot (repeatable)
python cli/src/debloat_engine.py --restore --package com.samsung.android.app.tips

# Choose what to bring back from a checklist of the packages that are uninstalled or disabled now
python cli/src/debloat_engine.py --restore --pick

# Start the local bridge for the web app (extra origin is optional, repeatable)
python cli/src/debloat_engine.py --bridge --allow-origin http://localhost:4321
```

Notes:
- `--action disable|uninstall` (default `disable`) applies to `--tier` or `--package`. With `--pick`, it skips the action question.
- `--pick` needs a terminal. The arrow keys move, Space toggles a package, `1`-`3` toggle a tier, `a`/`n` select all or none of the rows shown, `/` filters while you type (every package, including those without a rule), Enter confirms, `q` cancels. Under the list the picker shows two texts about the highlighted package: what stops working without it, when its rule says so, then what the package is. `/` searches both texts too. Critical (Tier 4) packages are never listed.
- Set `AI_PHONE_DEBLOATER_PICKER=line` for a picker that takes typed commands (`1,3,5-8`, `g1`, `a`/`n`, `/text`, `i 3` to describe row 3) instead of key presses, for example with a screen reader. The picker also switches to it when the terminal cannot report single keys.
- `--scan` prints the tier counts and the Tier 1-3 packages; `--verbose` adds protected packages, packages without a rule and the adb commands, which hold the phone's serial number. The count of Tier 1, 2 or 3 is followed by `(N disabled)` when packages of that tier are disabled, as in `Tier 1 (Safe Bloat):  3 (3 disabled)`. `--export-json` and `--export-csv` always hold every package and the serial number, and can be used together.
- `--category NAME` (repeatable) narrows `--scan`, `--tier` and `--pick` to the rules of that category: `bloatware`, `optional_feature`, `telemetry`, `carrier`, `adware` or `voice_assistant`. An unknown name stops the run and lists the known ones. The flag needs one of those three and cannot be combined with `--package` or `--packages-from`.
- `--package`: critical (Tier 4) packages are refused with a non-zero exit, and the run changes nothing. A named package that the run skips as protected (it is in use or, for an uninstall, it is not a system app or the phone has Android 7.1 or older) makes the run end with exit code `1`, also in a dry run. The other named packages stay in the plan. A package with no rule is allowed with a warning and uses `--action`.
- `--packages-from FILE` (repeatable) adds the names in a file to `--package`. The file is plain text (one name per line, `#` starts a comment) or JSON with a `packages` list, such as a snapshot from the CLI, the bridge or the web app. The flag also reads a file in UTF-16 with a byte order mark, which is what Windows PowerShell 5.1 writes with `>`. A file without names is an error. `--packages-from snapshot.json` plans the packages of that snapshot again; the action is the `--action` you pass (default `disable`), not the one the snapshot recorded. A scan export is read too, but a whole one also names the protected packages, so the run refuses it: cut it down to the packages you want first.
- `--exclude NAME` (repeatable): a run that disables or uninstalls leaves the package alone, whether it comes from `--tier`, `--package`, `--packages-from` or `--pick`. Every form of `--restore` leaves it alone too. An excluded package does not change the exit code.
- `--restore` cannot be combined with `--tier`, `--scan`, `--action`, `--category`, `--reboot-check`, `--no-backup` or an export flag, and `--restore SNAPSHOT` cannot be combined with `--pick`. It refuses a scan export, which records no change to undo. [Rollback & Disaster Recovery](#rollback-disaster-recovery) says what each form of it does.
- `--user N`: snapshots record the user, and `--restore` uses the user stored in the snapshot.
- The plan and the confirmation list show the app name beside each package id.
- `--report-json PATH` writes one JSON file about the run, also when the run fails or is interrupted with Ctrl+C: the exit code, the error message if there was one, the device, the Android user the run acted on, and what happened to each package (done, failed, skipped as protected, not attempted). A change and a restore each write a fixed set of keys: one that does not apply holds `null` or an empty list. `report`, the part about the packages, is `null` for a scan, and when an error or Ctrl+C ends the run before its plan. The device is the phone that the reported change or restore was made on, and with a `report` of `null` the phone that is connected. The engine checks `PATH` before the run; if it cannot write the file there, the run ends with an error and changes nothing on the phone. It checks the path of `--export-json`, `--export-csv` and `--export-ai` in the same way. Wrong usage (exit code `2`) writes no file. The file holds the phone's serial number.
- `--export-ai [PATH]` writes one Markdown file for an AI assistant, alone or next to `--scan`, `--tier`, `--package`, `--packages-from` or `--pick`; menu option `6` writes the same file. It lists the packages that have a Tier 1-3 rule and, of the packages without a rule, only the system apps. When the phone did not say which apps are system apps, the file lists no package without a rule and says `unknown` in its column **System app**. It holds no serial number. Without a path it goes to `~/AiPhoneDebloater/backups/`. Next to a run that changes packages, this file and the scan exports show the state before the change.
- Each time the CLI connects to a phone, also for a scan or a dry run, it writes `~/AiPhoneDebloater/known_devices.json`: the serial number, manufacturer and model of each phone it has connected to, with the time and kind (USB or Wi-Fi) of the last connection and, for Wi-Fi, the phone's address on the network. The CLI reads this file to reconnect to such a phone when you choose that in its connection menu. A run without a terminal that finds no phone connects to none by itself: it reads the file only to name in its error the phone that was connected last, when that was over Wi-Fi, with the `--wireless` address to pass. You can delete the file: the next connection writes it again.
- `--switch-transport usb|wireless` switches the connection of the phone between USB and Wi-Fi and exits. After a switch to Wi-Fi the phone accepts adb on TCP port `5555` until it restarts, also after a switch back to USB. With `--dry-run` the command sends nothing to the phone and ends with an error.
- `--reboot-check`: after a change that succeeded, the engine restarts the phone and waits until it has started. If it does not, the engine prints the `--restore` flags that undo the run and exits with `1`. USB only. Outside the interactive menu the flag needs `--tier`, `--package`, `--packages-from` or `--pick`; without one of them it is wrong usage. `--yes` does not imply it; the interactive menu asks instead. This check, the in-use check, the limit of uninstalls to system apps and the early stop were tried on a simulated phone only: they are not yet confirmed on a real phone.
- Exit codes: `0` done, also when a `--tier` or `--pick` run skipped packages as protected; `1` a package failed, a package named with `--package` or `--packages-from` was skipped as protected, the run was cancelled or stopped, or an error; `2` wrong usage; `130` interrupted with Ctrl+C. In the `--pick` list and during `--qr-pair`, Ctrl+C cancels: exit code `1`.
- When the reader of the output leaves (`| head`, a pager that is quit) after a run has begun to change the phone, the run goes on to its end. It drops the lines that it can no longer write, and its exit code and its report file are those of the whole run. Before that point, a write that fails ends the run with an error, exit code `1`. Do not count on that to stop a run: Python holds lines for a pipe back, so the write that fails can come after the first change. At the end of a run, a write that fails because the reader has left is dropped too.
- A flag cut short, such as `--dry` for `--dry-run`, is wrong usage. So is `--bridge`, `--list-snapshots`, `--diagnostics`, `--qr-pair` or `--switch-transport` beside another action (`--scan`, `--tier`, `--package`, `--packages-from`, `--pick`, `--restore`, an export flag or another of these five); `--wireless IP:PORT` beside `--switch-transport` is allowed and names the phone. `--action` or `--no-backup` without `--tier`, `--package`, `--packages-from` or `--pick` is wrong usage too. So is `--port` without `--bridge`, and one file given to two of `--report-json`, `--export-json`, `--export-csv` and `--export-ai`. An empty value for `--serial`, `--adb-path`, `--manufacturer`, `--report-json`, `--restore`, `--wireless` or an export flag, for example from an unset shell variable, is an error: the flag never counts as not given. `--bridge`, `--list-snapshots`, `--diagnostics` and `--qr-pair` do not read `--wireless`, whatever its value.
- adb: the engine and the bridge run the adb that `--adb-path` names, else the one that the variable `AI_PHONE_DEBLOATER_ADB_PATH` names, else the first one they find: in the tool's own `tools/platform-tools` folder (`cli/tools/platform-tools` in a clone) when the adb there starts, in the folders of the `PATH`, then in the usual install folders. A `--adb-path` or an `AI_PHONE_DEBLOATER_ADB_PATH` that names no adb ends the run with an error, and no other adb is used in its place. When a command needs adb and none is found, the tool downloads Android platform-tools (Windows, macOS, x86-64 Linux) from `dl.google.com` into that folder, but only when the variable `AI_PHONE_DEBLOATER_FETCH_ADB` is `1`. The launchers set it to `1` unless it is already set, so `AI_PHONE_DEBLOATER_FETCH_ADB=0` forbids the download. The engine and the bridge, started without a launcher and without the variable, download nothing.
- The launchers (`cli/bin/debloat.sh`, `cli\bin\debloat.bat`) accept the same flags. Started without arguments, they open the interactive menu; where there is no terminal (for `debloat.bat`: where its input is not the console), they end with the usage error of the engine, exit code `2`. Without Python 3.11 or newer they ask before they install Python. `debloat.sh` shows the install command and asks at the terminal: no answer within `60` seconds means no. `debloat.bat` asks at a console, not when its input is a pipe, a file or `NUL`, and there only an answer that starts with `y` is a yes: Enter alone means no. Where a launcher cannot ask, it installs nothing and ends with exit code `1`.

---

<a id="rollback-disaster-recovery"></a>
## 🔄 Rollback & Disaster Recovery

Every change AI-Phone-Debloater makes can be undone, from its snapshot or by hand:

### 1. Automated Snapshot Restore (1-Click)
Before a disable or an uninstall (unless `--no-backup` is passed), the engine creates a timestamped JSON snapshot under `~/AiPhoneDebloater/backups/`:
```bash
python cli/src/debloat_engine.py --restore <SNAPSHOT_FILENAME>
# or, with no value, the newest snapshot of the connected phone:
python cli/src/debloat_engine.py --restore
# only the named packages of a snapshot (repeatable):
python cli/src/debloat_engine.py --restore <SNAPSHOT_FILENAME> --package <package_name>
# no snapshot needed: bring the named packages back directly (install for the user, then enable):
python cli/src/debloat_engine.py --restore --package <package_name>
# or tick them in a checklist of the packages that are uninstalled or disabled now:
python cli/src/debloat_engine.py --restore --pick
```
`--restore` puts each package of the snapshot back: one that was enabled before the run is put back and enabled, and one that was already disabled is put back but not enabled. If the run uninstalled such a package, Android can bring it back enabled. Packages that are not in the snapshot are left as they are. Under its summary line (`Restore: N restored, M failed, K skipped.`) a restore prints up to two more lines: `N of them were on already.` and `N were disabled before this snapshot: put back, not enabled.` For one package they say `was` in place of `were`. After a `--restore` with no value, a last line says when this phone has older snapshots, which the restore did not touch: `--list-snapshots` names them. That line says that the snapshots exist, not that packages are still disabled or uninstalled. With `--dry-run` a restore prints what it would do and changes nothing. `--restore` also reads a snapshot file downloaded from the web app. A snapshot records the phone's serial number and model. `--restore` with no value takes only a snapshot of the connected phone, which it knows by both. A snapshot that names its phone only by a Wi-Fi address, an mDNS name or an emulator name is not known to be this phone's, because another phone can have that name later. Release 1.4.0 and older wrote such snapshots over Wi-Fi. A snapshot file of the web app for a phone that the bridge reached over Wi-Fi counts as one too: the CLI does not read the hardware serial that such a file can hold. The one exception is a phone that reports no serial number: adb's name for it is all that is known of it, so its snapshot is found by that name. `--restore <SNAPSHOT_FILENAME>` of a snapshot that is not known to be this phone's says which phone the snapshot was taken on. It then names the connected phone, or says that the snapshot names its phone only by an address or a name that another phone can have now. Unless `--yes` is passed, it asks `Restore it to this phone?` before it changes anything. Without a terminal and without `--yes` it changes nothing and ends with an error. A dry run asks nothing and needs no terminal.

### 2. Manual Raw ADB Single-Package Recovery
If you ever need to restore an individual app without running the full engine:

```bash
# Re-enable a disabled app:
adb shell pm enable <package_name>

# Reinstall an uninstalled-for-user app (restores APK with preserved data):
adb shell cmd package install-existing --user 0 <package_name>
```

---

<a id="frequently-asked-questions"></a>
## ❓ Frequently Asked Questions

<details>
<summary><strong>Do I need root access to debloat my phone?</strong></summary>
<p><strong>No.</strong> AI-Phone-Debloater operates 100% rootless using standard Android Debug Bridge (ADB) commands for one Android user (User 0 unless you pass <code>--user N</code> to the CLI). It does not root the phone, unlock the bootloader or write to the system partition.</p>
</details>

<details>
<summary><strong>Will debloating affect OTA system software updates?</strong></summary>
<p><strong>No, with one exception.</strong> Because debloating operates at the level of one Android user (User 0 unless you pass <code>--user N</code> to the CLI) without altering read-only system partitions (dm-verity remains intact), official manufacturer OTA updates continue to download and install normally. The exception is one Tier 3 rule, the Transsion OTA updater (<code>com.transsion.otaupdate</code>) on Tecno, Infinix and itel phones: disabling it stops system updates until you enable it again. An update can also turn some disabled packages back on; run the tool again afterwards.</p>
</details>

<details>
<summary><strong>Will debloating trip Samsung Knox or break Google Pay?</strong></summary>
<p>AI-Phone-Debloater does not root the phone, unlock the bootloader, flash anything or write to the system partition. Whether that matters for Knox or for a warranty is for the manufacturer and the seller to say, and this project does not test Play Integrity results or individual banking apps, so it makes no promise about them. An app that depends on a package you disabled can stop working; if that happens, restore the package from the snapshot. Google Play services (<code>com.google.android.gms</code>) is on the critical list, so the tool refuses to disable it.</p>
</details>

<details>
<summary><strong>Can I restore an uninstalled app later?</strong></summary>
<p><strong>Yes.</strong> The tool uninstalls only system apps. They stay on the read-only system image and are only unregistered for one Android user (User 0 unless you pass <code>--user N</code> to the CLI), so you can re-register one with <code>adb shell cmd package install-existing --user 0 &lt;package&gt;</code>, with <code>--restore --package &lt;package&gt;</code> or with a snapshot restore. After a run with <code>--user N</code>, put that number in place of <code>0</code>, and pass <code>--user N</code> to <code>--restore --package</code> too.</p>
</details>

<details>
<summary><strong>What is the difference between disable and uninstall?</strong></summary>
<p><code>disable</code> freezes the app in place so it cannot execute or consume background memory. <code>uninstall</code> (via <code>pm uninstall -k --user 0</code>) unregisters the package completely from User 0 while retaining user database files. An uninstall is done only for system apps, the packages that <code>pm list packages -s</code> lists. Any other package is skipped with the reason, because restore could not bring it back: disable it instead, or uninstall it on the phone. We recommend <code>disable</code> as the safest primary choice.</p>
</details>

<details>
<summary><strong>How do I undo all changes if I sell or service my phone?</strong></summary>
<p>Each run that disabled or uninstalled a package has its own snapshot, unless it ran with <code>--no-backup</code>. <code>python cli/src/debloat_engine.py --restore</code> puts the packages of the newest snapshot of the connected phone back, and its last line says when this phone has older snapshots; <code>--list-snapshots</code> shows the others, and each one is restored the same way. <code>--restore --pick</code> lists every package that is uninstalled or disabled now, so you can tick what to bring back. Alternatively, a factory reset returns the device to factory stock condition since read-only system partitions (<code>/system</code>) are never altered.</p>
</details>

<details>
<summary><strong>Which Android versions are supported?</strong></summary>
<p>On Android 7.1 or older the code uninstalls nothing, because an uninstall could not be undone there. This project does not publish a list of tested versions. It needs USB debugging. On Android 11+, zero-cable Wireless ADB debugging with mDNS endpoint discovery and code/QR pairing is natively supported.</p>
</details>

---

<a id="contributing-community"></a>
## 🤝 Contributing & Community

Contributions are welcomed! We actively accept pull requests for new OEM rule databases, bug fixes, and documentation improvements.

1. Review [CONTRIBUTING.md](CONTRIBUTING.md) and [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md).
2. Validate any proposed rule changes locally using our test suite (the same commands CI runs). Where the command `python` is missing (as on macOS, Debian and Ubuntu without extra packages) or pip refuses to install into the system Python, make a virtual environment first, with Python 3.11 or newer: `python3 -m venv .venv`, then `. .venv/bin/activate`.
   ```bash
   python cli/tests/validate_rules.py
   python -m unittest discover -s cli/tests -b
   python cli/sync_version.py --check
   ```
3. Open a Pull Request against the `QA` branch, referencing the OEM model and Android version tested.

---

## 📄 License

This project is open-source software licensed under the [MIT License](LICENSE).  
Copyright © 2026 [Rovoxia](https://rovoxia.com). All rights reserved.
