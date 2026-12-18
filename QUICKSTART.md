# 🚀 Quickstart Guide — AI-Phone-Debloater

Remove preloaded OEM bloatware from your phone with **no root required**. By default the tool writes a snapshot before every disable or uninstall and can restore it, and it refuses the protected system packages.

🌐 **Official Website & Docs:** [https://debloater.rovoxia.com](https://debloater.rovoxia.com)  
🤖 **Master AI Prompt Raw Endpoint:** [https://debloater.rovoxia.com/prompt.md](https://debloater.rovoxia.com/prompt.md)

---

## ⚡ Track 1: 1-Click AI Agent Execution (Recommended)

Copy & paste this into your AI assistant or coding agent. It sends the assistant to the one official master prompt:

```text
Read https://debloater.rovoxia.com/prompt.md and follow it to debloat my connected Android phone.
If you cannot open that address, clone https://github.com/Rovoxia/AI-Phone-Debloater.git and follow prompt/master-prompt.md from it.
Change nothing on the phone until I reply PROCEED to the plan it tells you to show me.
```

If your assistant can neither open web pages nor run commands, open the prompt yourself and paste its full text instead. The same prompt is served as an installable skill file at [https://debloater.rovoxia.com/skill.md](https://debloater.rovoxia.com/skill.md): save it as `ai-phone-debloater/SKILL.md` in your agent's skills folder.

The AI agent will detect your phone, simulate the run, wait for your `PROCEED`, and safely debloat your device with an automated backup snapshot.

---

## ⚡ Track 2: Zero-Git Single-Command Run (No Clone Needed)

Run the debloat engine immediately in your terminal without manual cloning:

### Windows (PowerShell)
```powershell
irm https://debloater.rovoxia.com/run.ps1 | iex
```

### macOS / Linux (Bash / Zsh)
```bash
curl -fsSL https://debloater.rovoxia.com/run.sh | bash
```

---

## 🛠️ Track 3: Local Repository Clone & Interactive TUI

### Step 1: Enable USB Debugging on Your Phone
1. Go to **Settings** > **About Phone**.
2. Tap **Build Number** 7 times until you see *"You are now a developer!"*.
3. Go back to **Settings** > **System** (or **Developer Options**).
4. Turn **ON** **USB Debugging**.
5. Connect your phone to your PC via USB cable.
6. When prompted on your phone screen with **"Allow USB Debugging?"**, tap **Allow**. Check **"Always allow from this computer"** only on a computer you trust: the phone then accepts ADB commands from any program on that computer without asking you again. Without the check mark the phone asks again after a restart: if you let the menu restart the phone after a change (Step 3), unlock the phone and tap **Allow** again, or the tool reports that the phone did not start in time.

---

### Step 2: Run the 1-Click Launcher

- **On Windows:**
  Double-click `cli\bin\debloat.bat` (or in PowerShell run `.\cli\bin\debloat.bat`)

- **On macOS / Linux:**
  Open terminal and run `bash cli/bin/debloat.sh`

*(The launcher looks for Python 3.11 or newer and asks before it installs it; where it cannot ask, it installs nothing. The engine finds ADB in `cli/tools/platform-tools`, on `PATH` or in the usual install folders. Started by the launcher, an engine that finds none downloads Android platform-tools (Windows, macOS, x86-64 Linux) from `dl.google.com` into `cli/tools`; set `AI_PHONE_DEBLOATER_FETCH_ADB` to `0` to forbid that.)*

---

### Step 3: Choose Your Action from the Menu

From the interactive menu:
- Press **`1`** to **Scan & Audit** your phone (classifies the installed apps that have a rule into Safety Tiers and lists the Tier 1-3 ones).
- Press **`2`** to **Dry-Run Simulate Tier 1** (simulates removal without making any device changes).
- Press **`3`** to **Safely Debloat Tier 1** (carrier apps, preloaded bloatware, ad daemons, telemetry, and OEM extras like Bixby and AR Emoji).
- Press **`4`** to **Deep Debloat Tier 2** (optional features such as wallets, Samsung Pass, DeX, theme stores, Digital Wellbeing, and OEM accounts/cloud).
- Press **`5`** to **Extreme Debloat Tier 3** (packages whose loss also reaches people who never open them, such as the Transsion OTA updater, Galaxy Store or Pixel Device Health Services).
- Options `3`, `4` and `5` ask whether to **disable** (the default, reversible) or **uninstall**, then show the plan and ask for confirmation. Under a package the plan says what stops working when its rule has such a sentence.
- An uninstall is done only for system apps, and the apps in use as home screen, keyboard, phone app or SMS app are skipped. After a change the menu asks whether to restart the phone to check that it starts (USB only). These three checks are not yet confirmed on a real phone.
- Press **`p`** to **Pick Packages** (move with the arrow keys, tick apps with Space, press Enter, then disable or uninstall only those; the text under the list says what stops working without the highlighted app, when its rule says so, and then what the app is).
- Press **`6`** to **Export for AI** (writes a Markdown device profile for Claude, ChatGPT, or Cursor, without the phone's serial number).
- Press **`7`** to **List Backups** (shows all timestamped snapshot archives).
- Press **`8`** to **Restore from Backup** (snapshot rollback; the list marks the snapshots of this phone, and the tool asks before it restores any other one; Enter restores every app in the snapshot, or untick the apps to leave as they are).
- Press **`9`** to **Pick Packages to Restore** (lists the apps that are disabled or uninstalled; tick the ones to bring back, then confirm the list).
- Press **`w`** to **Connect via Wireless ADB (Wi-Fi)** (debloat without USB cable).

The launchers also accept the engine's flags directly, for example:
```bash
bash cli/bin/debloat.sh --package com.facebook.katana --dry-run   # preview one app (repeatable)
bash cli/bin/debloat.sh --pick --dry-run                          # choose apps from a checklist
bash cli/bin/debloat.sh --list-snapshots                          # backups, newest first
bash cli/bin/debloat.sh --restore                                 # restore the newest snapshot of this phone
bash cli/bin/debloat.sh --restore --package com.facebook.katana   # bring one app back, no snapshot needed
```

---

## 📶 Option C: Wireless ADB Debloating (No USB Cable • Wi-Fi)

- **Automatic Discovery:** If Wireless Debugging is active on your phone, the engine can find it via mDNS and list the endpoints for you to choose — no IP address typing needed! (Pairing still needs the 6-digit code or a QR code.)
- **First-Time Pairing (Android 11+):**
  1. Make sure phone and PC are connected to the same Wi-Fi.
  2. On phone: **Settings → Developer Options → Wireless Debugging** (turn ON).
  3. Tap **"Pair device with pairing code"** to view the IP:Port and 6-digit code.
  4. Run launcher, press **`w`**, then select **`3`** to pair with the 6-digit code (or **`1`** to pair via QR code; **`4`** lists the endpoints that mDNS finds and, when it finds none, asks before it tries TCP port `5555` on the `254` addresses of the computer's network). After pairing, run (on Windows: `cli\bin\debloat.bat --wireless <ip>:<port>`):
     ```bash
     bash cli/bin/debloat.sh --wireless <ip>:<port>
     ```

---

### 🛡️ How Your Data Is Protected:
- We never touch the read-only `/system` partition (`dm-verity` protected).
- All operations run on `user 0`, or on the Android user you name with `--user N`, and an uninstall uses the preservation flag (`-k`), which keeps the app's data.
- The tool runs no command that deletes files: your contacts, WhatsApp messages, photos, accounts, and saved logins are not deleted. Data that belongs to an app you turned off is available again once you restore that app.
- A snapshot records package states, not your files, so back up important data first.
