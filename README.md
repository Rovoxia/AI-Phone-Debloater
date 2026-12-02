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
[![Curated Rules](https://img.shields.io/badge/Curated%20Rules-352%20Packages-orange.svg?style=flat-square)](cli/rules/)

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
| **Is root required?** | **No root required.** Operates strictly via Android user-space (`User 0`) permissions (`pm disable-user`, `pm uninstall -k`). |
| **Does it trip Samsung Knox or void warranty?** | It does not root the phone, unlock the bootloader, flash anything or write to the system partition. Whether that matters for Knox or for a warranty is for the manufacturer and the seller to say, so this project cannot promise how they treat a debloated phone. |
| **Do banking apps and Google Pay continue working?** | This project does not test Play Integrity results or individual banking apps, so it makes no promise about them. An app that depends on a package you disabled can stop working; if that happens, restore the package from the snapshot. |
| **Are package removals reversible?** | **100% reversible.** Automatic timestamped JSON snapshots are created in `~/AiPhoneDebloater/backups/` before any mutation (unless `--no-backup` is passed). |
| **Can critical system packages be removed accidentally?** | **No.** Sentinel blacklist permanently protects **89 unique Tier 4 packages** (all 89 in `critical-do-not-touch.json`, loaded into `HARDCRITICAL_PACKAGES`; union 89) — SystemUI, Telephony, Keystore, framework, and modem HALs are never touched. |
| **What platforms are supported?** | Windows (PowerShell/CMD), macOS (Zsh/Bash), Linux (Bash), and Wireless ADB over Wi-Fi (wireless debugging needs Android 11 or newer). |

---

## 📌 Executive Summary

**AI-Phone-Debloater** is an open-source, rootless Android optimization engine designed to safely freeze, disable, and uninstall preloaded carrier bloatware, aggressive OEM surveillance daemons, and background telemetry services without root, an unlocked bootloader or any write to the system partition.

Unlike legacy debloating scripts that execute unvetted package removal commands blindly, AI-Phone-Debloater introduces a **4-Tier Safety Model**, a **sentinel blacklist of 89 unique Tier 4 critical OS packages**, and an **automatic JSON rollback snapshot manager**. It operates strictly in Android user-space (`User 0`) with zero external pip dependencies — running entirely on Python's standard library and the official Android Debug Bridge (`adb`).

### 🚀 Key Benefits & Safeguards
- **⚡ Less Background Activity:** Disabling preinstalled apps stops their background services, which frees memory and reduces background battery and data use. The gain depends on the phone and on what was running; this project does not publish measurements.
- **🛡️ 100% Reversible & Safe:** Modifies only User 0 package registration state while keeping application private caches intact via the `-k` preservation flag.
- **🔒 No Root, No Bootloader Unlock:** The tool does not root the phone, unlock the bootloader, flash anything or write to the system partition. This project does not test Knox, warranty, Play Integrity or banking-app outcomes, so it makes no promise about them.

> [!WARNING]
> ### ⚠️ Safety & Best Practices Notice • `No Root Required`
> Uses safe User 0 commands (`disable-user` / `uninstall -k`) with 89 core OS packages hard-blocked. Because OEM skins vary, Tier 2/3 removal may disrupt dependent features. **Always back up important photos, chats, and data before modifying packages.**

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

*What this does:* Downloads the lightweight engine into `$HOME/.ai-phone-debloater`, verifies Python 3.11+, checks ADB connectivity, and launches the interactive terminal menu.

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
Connect your phone and PC to the same Wi-Fi network, enable **Wireless Debugging** in Developer Options, and run:
```bash
python cli/src/debloat_engine.py --wireless 192.168.1.50:5555
```
*(On Android 11+ the engine can also discover wireless debugging endpoints via mDNS and list them for you to choose; pairing still requires the pairing code or a QR code via `--qr-pair`).*

---

### Option D: WebApp Workspace (In-Browser ADB)

Audit and debloat your phone visually directly inside your browser at **[debloater.rovoxia.com/app](https://debloater.rovoxia.com/app)**:
- **Direct WebUSB (Chrome, Edge, Brave, Opera):** Plug in your USB cable and connect instantly with in-browser WebUSB.
- **1-Click Local ADB Bridge (All Browsers & OS):** Single-command setup that starts a lightweight bridge and auto-opens the workspace:
  - **Windows (PowerShell 5.1+):**
    ```powershell
    irm https://debloater.rovoxia.com/bridge.ps1 | iex
    ```
  - **macOS / Linux (Bash / Zsh):**
    ```bash
    curl -fsSL https://debloater.rovoxia.com/bridge.sh | bash
    ```
- **Interactive Features:** Real-time package explorer, 4-tier filtering, 1-click batch freezing (`pm disable-user --user 0`), a confirmation dialog before every change that lists each package with its app name, "Export CSV" of the currently filtered package list, live execution terminal drawer, and pre-mutation JSON snapshots with instant rollback. The web app has no dry-run mode; for a dry run, use the CLI's `--dry-run` flag.

#### 🔑 Bridge session token
The bridge listens on `127.0.0.1:53123`, accepts only a loopback `Host` and allowlisted web origins, and requires a per-session token on every route except `GET /health`. Requests without a matching `X-Bridge-Token` header get `401`.
- The one-click scripts generate a fresh random token per run, pass it to the bridge in `AIPD_BRIDGE_TOKEN`, and open `https://debloater.rovoxia.com/app?bridge=1#token=<token>`. The token sits in the URL fragment, which browsers do not send to servers; the web app moves it to `sessionStorage` and removes it from the address bar.
- If you start the bridge yourself (`python cli/src/bridge_server.py` or `python cli/src/debloat_engine.py --bridge`), it generates a token and prints the URL to open. If the web app asks for a token, paste that URL. Treat it as a password for that session.
- To set your own token, `AIPD_BRIDGE_TOKEN` must be at least 16 characters from `A-Z a-z 0-9 . _ ~ -`.
- For `npm run dev`, allow the dev origin: `python cli/src/bridge_server.py --allow-origin http://localhost:4321` (repeatable; also works with `--bridge`).
- Direct callers send the header:
  ```bash
  curl -H "X-Bridge-Token: <token>" http://127.0.0.1:53123/devices
  ```

#### 📶 Pair over Wi-Fi from the web app

With the local bridge running, open the URL it prints (or choose **Connect to the local bridge** on `/app`). The page contacts 127.0.0.1 only after you choose the bridge; your browser may then ask whether the page may reach other apps on this device, and the answer has to be Allow. The page keeps the device list up to date by itself, so a phone plugged in or authorized later appears without a reload, and several devices are offered as a list to choose from.

Wi-Fi needs Android 11 or newer, Wireless debugging turned on, and the phone on the same Wi-Fi network as the computer. Choose **Pair over Wi-Fi with a QR code**, then on the phone go to Settings > Developer options > Wireless debugging > Pair device with QR code and scan the code on screen. The code is valid for two minutes and for one pairing only; closing the dialog cancels it. The code never leaves your machine: the browser gets it from the bridge on 127.0.0.1, using the session token. Under **Connect over Wi-Fi** the page can also pair with the six-digit pairing code, connect to an already paired phone by IP address and port, and list the phones adb finds on the network. The bridge pairs and connects through the adb on your computer, and the phone then opens in the app like a USB device.

---

<a id="safety-tiers"></a><a id="4-tier-safety-model"></a>
## 🛡️ 4-Tier Safety Model

Every Android package evaluated by AI-Phone-Debloater is classified strictly into one of four safety tiers:

| Tier | Category | Description | Typical Packages | Risk Level |
| :---: | :--- | :--- | :--- | :---: |
| **Tier 1** | **Safe Bloat** *(Default)* | 196 rules: carrier apps, preloaded partner apps, OEM ad daemons, telemetry, plus OEM extras like Bixby, AR Emoji/AR Zone, game hubs and duplicate OEM cloud apps. | `com.miui.msa.global`<br>`com.facebook.katana`<br>`com.amazon.appmanager`<br>`com.netflix.partner.activation` | 🟢 **Lowest Risk**<br>(Suitable for most users) |
| **Tier 2** | **Advanced Debloat** | 66 rules: optional features some people use: wallets/Samsung Pass, DeX, Link to Windows, theme stores, Android Auto, Digital Wellbeing, routines, accessibility, OEM accounts/cloud, stock notes/recorder/file apps. | `com.samsung.android.app.routines`<br>`com.heytap.cloud`<br>`com.miui.notes`<br>`com.google.android.apps.wellbeing` | 🟡 **Low Risk**<br>(Review feature usage) |
| **Tier 3** | **Extreme Debloat** | 1 rule: the Transsion OTA updater. Disabling it stops system updates. | `com.transsion.otaupdate` | 🟠 **Moderate Risk**<br>(Loses OS updates) |
| **Tier 4** | **Critical Core** *(Sentinel)* | 89 packages: Android framework, telephony, keystore, package installer, plus stock dialer, contacts, SMS, keyboards and launchers. | `android`<br>`com.android.systemui`<br>`com.android.phone`<br>`com.android.packageinstaller` | 🔴 **HARD-BLOCKED**<br>(Never touched) |

> [!WARNING]
> ### ⚠️ Safety & Best Practices Notice • `No Root Required`
> Uses safe User 0 commands (`disable-user` / `uninstall -k`) with 89 core OS packages hard-blocked. Because OEM skins vary, Tier 2/3 removal may disrupt dependent features. **Always back up important photos, chats, and data before modifying packages.**

### ⚙️ How Safety Tiers Work (Engine Decision Pipeline)

1. **Inviolable Core Sentinel (Tier 4 Guardrail)**  
   The engine initializes by loading 89 critical operating system packages from `cli/rules/critical-do-not-touch.json` and internal kernel safeguards into memory. Any package marked as Tier 4 (`com.android.systemui`, telephony stack, keystore biometrics) is **permanently blocked** and cannot be removed, frozen, or bypassed by any argument or AI prompt.

2. **OEM Skin Auto-Discovery & Dynamic Rules**  
   The engine queries device properties via ADB (`ro.product.manufacturer`, `ro.product.model`) and dynamically matches the corresponding OEM rulebook (`samsung-oneui.json`, `xiaomi-miui-hyperos.json`, `oneplus-oxygenos.json`, `google-pixel.json`, etc.) alongside `universal-safe-to-remove.json`.

3. **Classification & Targeted Debloat**  
   - **`--tier 1` (Safe Bloat):** Recommended default. Freezes carrier apps, partner bloat (Facebook, Netflix, Microsoft), ad daemons, telemetry and OEM extras such as Bixby and AR Emoji, without affecting core OS features.
   - **`--tier 2` (Advanced):** Freezes optional OEM and Google features (wallets, Samsung Pass, DeX, Link to Windows, theme stores, Digital Wellbeing, OEM accounts/cloud, stock utilities). Safe if you don't use those features.
   - **`--tier 3` (Extreme):** Currently one rule: the Transsion OTA updater, which stops system updates when disabled. Stock dialer, contacts, SMS, keyboards and launchers are Tier 4 and never touched.

4. **Dry-Run Simulation Before Execution**  
   Run `python cli/src/debloat_engine.py --tier 1 --dry-run` to inspect a full table of proposed changes, package descriptions, and reasons before modifying your device.

5. **Automated Rollback Snapshot & Reversible State**  
   Before any package state is changed (unless `--no-backup` is passed), an automated timestamped JSON snapshot (`~/AiPhoneDebloater/backups/snapshot_<model>_<timestamp>.json`) is saved safely in your user home directory. Debloat commands use `disable-user` or `uninstall -k` (which preserves user application data in `/data/user/0/`), enabling instant 1-click restore via `--restore <SNAPSHOT>`.

---

<a id="comparison-matrix"></a>
## 📊 Comparison Matrix

How AI-Phone-Debloater compares against traditional Android debloating solutions:

| Feature / Capability | AI-Phone-Debloater | UAD-ng | ADB AppControl | Shizuku Based Tools | Manual ADB Shell |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **AI Agent Native Integration** (Claude, Cursor, GPT) | ✅ **First-Class** | ❌ No | ❌ No | ❌ No | ❌ No |
| **Zero-Git Single-Command Runners** (`run.ps1`/`run.sh`) | ✅ **Yes** | ❌ No | ❌ No | ❌ No | ❌ No |
| **Python Standard Library Only** (0 pip install) | ✅ **Yes** | ❌ Rust binary | ❌ .NET binary | ❌ Android APK | ⚠️ Shell syntax |
| **Protected Core Blacklist** (89 unique Tier 4) | ✅ **Inviolable** | ⚠️ Community list | ⚠️ Basic | ⚠️ None | ❌ None |
| **Automated JSON Rollback Snapshots** | ✅ **Automatic** | ⚠️ Partial | ⚠️ Paid edition | ❌ No | ❌ Manual |
| **Root Required?** | ❌ **No Root** | ❌ No Root | ❌ No Root | ❌ No Root | ❌ No Root |
| **Cross-Platform Support** (Windows, macOS, Linux) | ✅ **Native** | ✅ Native | ❌ Windows only | 📱 On-device | ✅ Native |
| **Open Source License** | ✅ **MIT** | ✅ GPL-3.0 | ❌ Closed Source | ✅ Apache-2.0 | 🌐 N/A |

---

<a id="oem-coverage-matrix"></a>
## 📱 OEM Coverage Matrix

Curated rule databases located in `cli/rules/` cover **352 unique packages** across the major Android OEM skins (263 removable bloat + 89 Tier 4 critical hard-blocked):

| Manufacturer | System Skin | Rule Database File | Packages | Targeted Services |
| :--- | :--- | :--- | :---: | :--- |
| **Samsung** | One UI 1.0 – 6.1+ | [`samsung-oneui.json`](cli/rules/samsung-oneui.json) | 44 | Bixby, AR Zone, Game Optimizing Service (GOS), Knox Analytics, Link to Windows, Quick Share telemetry. |
| **Xiaomi / POCO / Redmi** | HyperOS & MIUI 10 – 14 | [`xiaomi-miui-hyperos.json`](cli/rules/xiaomi-miui-hyperos.json) | 27 | MSA Ad Service, Joyose daemon, Mi Pay, GetApps store, Analytics, Hybrid Accessory, Mi Browser. |
| **Google** | Pixel Experience | [`google-pixel.json`](cli/rules/google-pixel.json) | 23 | Pixel Tips, Ambient Music Recognition, Device Personalization Services, ARCore, Feedback loggers. |
| **OnePlus** | OxygenOS & ColorOS Base | [`oneplus-oxygenos.json`](cli/rules/oneplus-oxygenos.json) | 19 | HeyTap Cloud, OPBugreport, Membership services, LogKit, Dirac Sound, Red Cable Club promo daemons. |
| **Oppo / Vivo / Realme** | ColorOS, Funtouch, Realme UI | [`bbk-oppo-vivo-realme.json`](cli/rules/bbk-oppo-vivo-realme.json) | 21 | HeyTap Cloud, Game Space overlay, Jovi voice services, V-Appstore, Theme Store push daemons. |
| **Motorola** | My UX & Hello UI | [`motorola.json`](cli/rules/motorola.json) | 15 | Moto Display, Moto Suggestions, Ready For analytics, Lenovo diagnostic telemetry. |
| **Transsion** | Tecno HiOS, Infinix XOS, itel | [`transsion-tecno-infinix.json`](cli/rules/transsion-tecno-infinix.json) | 29 | Palm Store, Carlcare telemetry, AHA Games, Phone Master optimization ads, HiOS launcher ads. |
| **Huawei** | EMUI | [`huawei-emui.json`](cli/rules/huawei-emui.json) | 4 | EMUI-specific bloat and telemetry daemons. |
| **Universal (All OEMs)** | Cross-Carrier & Preloads | [`universal-safe-to-remove.json`](cli/rules/universal-safe-to-remove.json) | 81 | Facebook AppManager / Installer, Microsoft OneDrive / Link, Netflix Activation, Google Partner Setup. |
| **Critical Core (Sentinel)** | Tier 4 — never touched | [`critical-do-not-touch.json`](cli/rules/critical-do-not-touch.json) | 89 | Android framework, telephony, keystore, package installer — hard-blocked. |

**Total:** 352 unique packages across 10 rule databases (263 removable bloat + 89 Tier 4 critical hard-blocked).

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

### 2. Physical Partitions Remain Untouched (`dm-verity` Intact)
Modern Android devices store system APKs inside read-only partitions (`/system`, `/product`, `/vendor`, `/system_ext`) protected by **dm-verity** (kernel-level cryptographic verification). Modifying these partitions requires bootloader unlocking and trips safety hashes. AI-Phone-Debloater **never** modifies `/system`. It only alters the application registration database for User 0, ensuring bootloader integrity remains untouched.

### 3. Application Data Directory Preservation (`-k` Flag)
When executing uninstalls, the `-k` parameter instructs Android's Package Manager to preserve the app's private data directory located in `/data/user/0/<package_name>/`. If an application is re-installed or re-enabled later, accounts, local preferences, and session tokens are preserved.

### 4. Code-Level Sentinel Blacklist
The core engine enforces a set of 89 fundamental operating system packages loaded from `cli/rules/critical-do-not-touch.json`. Even if an AI agent, custom rule, or user argument commands the removal of packages such as `com.android.systemui` or `com.android.phone`, the engine **intercepts and aborts** the action immediately before execution.

---

<a id="cli-engine-command-reference"></a>
## 💻 CLI Engine Command Reference

The core engine is located at `cli/src/debloat_engine.py` and supports full non-interactive automation:

```bash
# Scan the connected device: tier counts and the Tier 1-3 packages (add --verbose to list every package)
python cli/src/debloat_engine.py --scan

# Export scan results to JSON for AI analysis
python cli/src/debloat_engine.py --scan --export-json device_profile.json

# Export scan results to CSV, one row per package, for an inventory or a spreadsheet
python cli/src/debloat_engine.py --scan --export-csv device_inventory.csv

# Run dry-run simulation for Tier 1 bloat (read-only, no modifications)
python cli/src/debloat_engine.py --tier 1 --dry-run

# Execute safe freezing for Tier 1 packages (recommended action)
python cli/src/debloat_engine.py --tier 1 --action disable

# Execute safe uninstallation for Tier 1 packages (keeps app data via -k)
python cli/src/debloat_engine.py --tier 1 --action uninstall

# Non-interactive script mode (bypasses terminal confirmation)
python cli/src/debloat_engine.py --tier 1 --action disable --yes

# Connect to device over Wireless ADB
python cli/src/debloat_engine.py --wireless 192.168.1.100:5555

# Target specific device when multiple phones are connected
python cli/src/debloat_engine.py --serial R58M123456X --tier 1 --action disable

# Preview one named package (repeatable; with --tier, only if it is in that tier)
python cli/src/debloat_engine.py --package com.facebook.katana --dry-run

# Choose packages from a checklist in the terminal (add --tier N to list one tier)
python cli/src/debloat_engine.py --pick --dry-run

# Act on another Android user, e.g. a work profile (default: 0)
python cli/src/debloat_engine.py --tier 1 --user 10 --dry-run

# List backup snapshots, newest first (no phone needed)
python cli/src/debloat_engine.py --list-snapshots

# Restore the newest snapshot of the connected phone
python cli/src/debloat_engine.py --restore

# Restore device state from a specific snapshot
python cli/src/debloat_engine.py --restore snapshot_SM-S911B_20261101_120000.json

# Start the local bridge for the web app (extra origin is optional, repeatable)
python cli/src/debloat_engine.py --bridge --allow-origin http://localhost:4321
```

Notes:
- `--action disable|uninstall` (default `disable`) applies to `--tier` or `--package`. With `--pick`, it skips the action question.
- `--pick` needs a terminal. The arrow keys move, Space toggles a package, `1`-`3` toggle a tier, `a`/`n` select all or none of the rows shown, `/` filters while you type (every package, including those without a rule), Enter confirms, `q` cancels. Critical (Tier 4) packages are never listed.
- Set `AI_PHONE_DEBLOATER_PICKER=line` for a picker that takes typed commands (`1,3,5-8`, `g1`, `a`/`n`, `/text`) instead of key presses, for example with a screen reader. The picker also switches to it when the terminal cannot report single keys.
- `--scan` prints the tier counts and the Tier 1-3 packages; `--verbose` adds protected packages and packages without a rule. `--export-json` and `--export-csv` always hold every package and can be used together.
- `--package`: critical (Tier 4) packages are refused with a non-zero exit. A package with no rule is allowed with a warning and uses `--action`.
- `--user N`: snapshots record the user, and `--restore` uses the user stored in the snapshot.
- The plan and the confirmation list show the app name beside each package id.
- The launchers (`cli/bin/debloat.sh`, `cli\bin\debloat.bat`) accept the same flags.

---

<a id="rollback-disaster-recovery"></a>
## 🔄 Rollback & Disaster Recovery

Every action performed by AI-Phone-Debloater is 100% reversible:

### 1. Automated Snapshot Restore (1-Click)
Before executing changes, the engine creates a timestamped JSON snapshot under `~/AiPhoneDebloater/backups/`:
```bash
python cli/src/debloat_engine.py --restore <SNAPSHOT_FILENAME>
# or, with no value, the newest snapshot of the connected phone:
python cli/src/debloat_engine.py --restore
```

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
<p><strong>No.</strong> AI-Phone-Debloater operates 100% rootless using standard Android Debug Bridge (ADB) User 0 permissions. It does not root the phone, unlock the bootloader or write to the system partition.</p>
</details>

<details>
<summary><strong>Will debloating affect OTA system software updates?</strong></summary>
<p><strong>No, with one exception.</strong> Because debloating operates at the User 0 level without altering read-only system partitions (dm-verity remains intact), official manufacturer OTA updates continue to download and install normally. The exception is the single Tier 3 rule, the Transsion OTA updater (<code>com.transsion.otaupdate</code>): disabling it stops system updates until you enable it again. An update can also turn some disabled packages back on; run the tool again afterwards.</p>
</details>

<details>
<summary><strong>Will debloating trip Samsung Knox or break Google Pay?</strong></summary>
<p>AI-Phone-Debloater does not root the phone, unlock the bootloader, flash anything or write to the system partition. Whether that matters for Knox or for a warranty is for the manufacturer and the seller to say, and this project does not test Play Integrity results or individual banking apps, so it makes no promise about them. An app that depends on a package you disabled can stop working; if that happens, restore the package from the snapshot. Google Play services (<code>com.google.android.gms</code>) is on the critical list, so the tool refuses to disable it.</p>
</details>

<details>
<summary><strong>Can I restore an uninstalled app later?</strong></summary>
<p><strong>Yes.</strong> Preloaded system apps live on the read-only system image and are only unregistered for User 0. You can re-register any app instantly using <code>adb shell cmd package install-existing &lt;package&gt;</code> or with our snapshot restore manager.</p>
</details>

<details>
<summary><strong>What is the difference between disable and uninstall?</strong></summary>
<p><code>disable</code> freezes the app in place so it cannot execute or consume background memory. <code>uninstall</code> (via <code>pm uninstall -k --user 0</code>) unregisters the package completely from User 0 while retaining user database files. We recommend <code>disable</code> as the safest primary choice.</p>
</details>

<details>
<summary><strong>How do I undo all changes if I sell or service my phone?</strong></summary>
<p>Run <code>python cli/src/debloat_engine.py --restore</code> (newest snapshot of the connected phone; <code>--list-snapshots</code> shows the others) to revert all packages to their exact previous state. Alternatively, a factory reset returns the device to factory stock condition since read-only system partitions (<code>/system</code>) are never altered.</p>
</details>

<details>
<summary><strong>Which Android versions are supported?</strong></summary>
<p>The code has no Android version check, and this project does not publish a list of tested versions. It needs USB debugging. On Android 11+, zero-cable Wireless ADB debugging with mDNS endpoint discovery and code/QR pairing is natively supported.</p>
</details>

---

<a id="contributing-community"></a>
## 🤝 Contributing & Community

Contributions are welcomed! We actively accept pull requests for new OEM rule databases, bug fixes, and documentation improvements.

1. Review [CONTRIBUTING.md](CONTRIBUTING.md) and [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md).
2. Validate any proposed rule changes locally using our test suite (the same commands CI runs):
   ```bash
   python cli/tests/validate_rules.py
   python -m unittest discover -s cli/tests
   python cli/sync_version.py --check
   ```
3. Open a Pull Request against the `QA` branch, referencing the OEM model and Android version tested.

---

## 📄 License

This project is open-source software licensed under the [MIT License](LICENSE).  
Copyright © 2026 [Rovoxia](https://rovoxia.com). All rights reserved.
