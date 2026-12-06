# AI-Phone-Debloater — Safety Guidelines

Read this document in full before running the debloat engine on a real device. It explains the Android package architecture, why personal data is safe, how the blacklist protects critical packages, and how to recover.

---

## 1. Android Package Architecture

Android installs applications as **packages** identified by a reverse-domain name (e.g. `com.google.android.youtube`). The package manager (`pm`, exposed through `adb shell pm`) is the gatekeeper for installation, removal, enabling, and disabling.

### Partitions and what lives where

| Partition | Path | What lives here | User accessible? | Touched by this tool? |
|---|---|---|---|---|
| System | `/system` | Android framework, default system apps, HALs | No (read-only, dm-verity protected) | **Never** |
| Vendor | `/vendor`, `/vendor.x86`, `/vendor_dlkm` | OEM firmware services, kernel modules | No | **Never** |
| User apps (per-UID) | `/data/app/<package>` | Installed APKs per user | Yes | Indirectly (registration only) |
| User private data | `/data/user/0/<package>` | User 0's app data, databases, preferences | Yes | **Preserved** (`-k`) |
| Shared media | `/data/media` | Pictures, videos, downloads | Yes | **Never** |
| Shared misc | `/data/misc` | System services' data: saved Wi-Fi networks, Bluetooth pairings, keystore | Partial | **Never** |

### The two boundaries this tool respects

1. **Never touch `/system` or `/vendor`.** On modern Android these are mounted read-only and protected by **dm-verity**. Modifying them requires an unlocked bootloader, root, and a custom recovery (TWRP). Attempting it can trigger a boot loop or permanent brick. AI-Phone-Debloater does none of this.

2. **Only touch one user profile: `user 0` unless you pass `--user N`.** All commands run as `pm <action> --user 0`, or for the Android user you name with the engine's `--user N` flag. They affect only that user's registration of a package, not the underlying system image.

---

## 2. `/system` partition vs user profiles (`--user 0`)

### `/system` (read-only, dm-verity)

The `/system` partition holds the Android framework and pre-installed system apps. It is mounted **read-only** and protected by **dm-verity**, a kernel-level verified-boot mechanism that hashes the partition at boot. Any modification to `/system` causes the hash check to fail and the device refuses to boot.

Because of this, you **cannot** delete bloatware from `/system` without root + a custom recovery. AI-Phone-Debloater never attempts it. There is no scenario in which this tool needs write access to `/system`.

### User profiles (`--user 0`)

Android supports multiple users. The primary user is `user 0`. When you "uninstall" an app for a user, Android does **not** delete the APK from `/system` (it can't — it's read-only). Instead it:

1. Unregisters the package for that user (removes it from the launcher, settings, and package list for that user).
2. Optionally removes the app's private data under `/data/user/0/<package>` — unless you pass `-k` (keep data).

This is why debloating via `pm uninstall -k --user 0` needs no root and can be undone for a system app: you are only changing **user-level registration state**, never the system image.

---

## 3. Deep dive: `pm uninstall -k --user 0` and `pm disable-user --user 0`

### `pm disable-user --user 0 <package>`

- Hides the app from the launcher, app drawer, and settings UI.
- The package stays **installed**; its APK and data remain on disk.
- The app cannot run (components are disabled), but it is fully registered.
- **Most reversible.** Restore with `adb shell pm enable --user 0 <package>`.
- **Use this by default** for bloatware you're unsure about.

### `pm uninstall -k --user 0 <package>`

- Unregisters the package for `user 0` (apps see it as uninstalled).
- The `-k` flag means **keep data**: the app's private directory under `/data/user/0/<package>` is preserved.
- Because `/system` is read-only, the APK itself usually remains on disk; only the user-level registration is dropped.
- **Reversible for system apps.** Reinstall for user 0 and data is still there thanks to `-k`.
- **System apps only.** For a package that `pm list packages -s` does not list, restore could not undo an uninstall. The engine, the bridge and the web app skip such a package and say why: disable it instead, or uninstall it on the phone. If the phone lists no system app at all, they take the answer as failed and uninstall nothing.
- **Android 8.0 or newer only.** A phone that reports an SDK level below 26 (Android 7.1 or older) has no `install-existing`, so restore could not undo an uninstall there. The engine, the bridge and the web app uninstall nothing on such a phone: disable instead.

### Why apps can be "uninstalled" without root

On modern Android, system apps live in `/system` or `/product` (read-only). `pm uninstall --user 0` does not delete those read-only APKs. It removes the package from the **current user's** view. That is why no root is required and why it cannot break the OS the way deleting files from `/system` would.

### Restoration: `cmd package install-existing`

To bring an uninstalled-for-user app back (a disabled app is re-enabled with `adb shell pm enable --user 0 <package>` instead):
```bash
adb shell cmd package install-existing <package>
```
This re-registers the existing (still-present) APK for `user 0`. Because data was preserved (`-k`) or never removed (`disable-user`), the app resumes with its accounts and settings intact.

---

## 4. Why personal data is safe

### Data partition vs APK registration

Personal data — photos, contacts, messages, WhatsApp databases, logins — lives under `/data/user/0/<package>/` (and shared media under `/data/media/`). None of that is part of the package's APK registration.

- `pm disable-user` never touches `/data/user/0` at all.
- `pm uninstall -k` explicitly **keeps** `/data/user/0` thanks to the `-k` flag.

AI-Phone-Debloater **never** runs:
- `pm uninstall --user 0 <package>` (without `-k`) — may drop data.
- `pm uninstall --user 0 --force <package>` — wipes data, no fallback.
- `rm -rf /data/...` or any direct filesystem deletion.

The tool only changes **package registration state** for one Android user (`user 0` unless you pass `--user N`) and runs no command that deletes files under `/data`, so your photos, contacts, WhatsApp data, and logins are not deleted.

### What `-k` actually preserves

When you run `pm uninstall -k --user 0 <package>`:
- Package registration for user 0 is removed.
- `/data/user/0/<package>` (databases, SharedPreferences, files, login tokens) is **kept**.
- If you later reinstall the package for user 0, Android re-links it to that same data directory, so the app comes back with its data.

---

## 5. Blacklist breakdown: code-level protection of critical packages

Some packages manage fundamental subsystems (status bar, telephony, radio, settings provider, Bluetooth, Wi-Fi, keystore). Touching them can break calls, networking, or boot. AI-Phone-Debloater protects them with **code-level checks** in `cli/rules/critical-do-not-touch.json` and the debloat engine. The same list holds the stock home screen, phone, SMS and contacts apps and each brand's own keyboard. The table gives examples; the file is the full list.

### Blacklisted categories (never remove or disable)

| Package / category | System role | Why it must not be touched |
|---|---|---|
| `com.android.systemui` | Status bar, navigation bar, notification shade, quick settings, system dialogs | Loss of the whole UI shell; can cause a boot loop |
| `com.android.server.telecom` | Telecom service: incoming, outgoing and emergency calls, the in-call screen | The dialer and telephony need it |
| `com.android.telephony` / `com.android.providers.telephony` | Telephony data: SIM, SMS, call state | The mobile network and emergency calls need it |
| `com.android.keychain` | Access to the credentials and private keys in the keystore | VPN, enterprise Wi-Fi and secure apps need it |
| `com.android.phone` / `com.android.server.telephony` | Call handling and the cellular radio backend (RIL) | Cellular network connectivity and emergency services need them |
| `com.android.settings` / `com.android.providers.settings` | The Settings app and the store of system, secure and global settings | The phone cannot be configured; many system services need the stored settings |
| `com.android.packageinstaller` | Installs, updates and removes apps, handles permissions | Packages can no longer be managed |
| `com.android.bluetooth` / `com.android.server.bluetooth` | Bluetooth stack and service | Bluetooth devices and features stop working |
| `com.android.wifi` / `com.android.wifi.service` / `com.android.server.wifi` | Wi-Fi stack: scanning, association, connectivity | Wireless networking stops |
| `com.google.android.gms` / `com.google.android.gsf` | Google Play services and the Google Services Framework | Removing them can prevent boot or break core functions |
| Stock home screens, e.g. `com.sec.android.app.launcher`, `com.miui.home`, `com.google.android.apps.nexuslauncher` | Home screen (launcher) | On these brands the recent-apps view or gesture navigation stops working without it |
| A brand's own keyboard, e.g. `com.samsung.android.honeyboard`, `com.google.android.inputmethod.latin` | Keyboard | Without a keyboard that works before the first unlock, the phone cannot be unlocked after a restart |
| Stock phone, SMS and contacts apps, e.g. `com.samsung.android.dialer`, `com.google.android.apps.messaging`, `com.samsung.android.app.contacts` | Calls, SMS, contacts | Calls and texts; other services may depend on the SMS app for verification codes |

A third-party keyboard that a brand preloads (SwiftKey, Baidu) is not on the list. The in-use check below covers whatever keyboard is selected.

### How code-level checks work

The debloat engine loads `cli/rules/critical-do-not-touch.json` before executing anything. Every package in a user's plan is compared against the blacklist:

- If a package **matches** the blacklist, the engine **refuses** the action, even if an AI agent recommended it.
- Before each disable or uninstall the engine and the bridge also ask the phone which app is its home screen, keyboard, phone app and SMS app. Over WebUSB the web app asks the phone itself. A package in one of those roles is skipped on every brand, whether or not it is on the list. If the phone gives no full answer, none of them changes anything: the engine ends the run with an error, the bridge answers with an error (HTTP `502`), and the web app shows the error. If the answer names no app for one of the roles, only the list protects that role. An answer that names no app at all counts as no answer.
- The engine never executes `pm uninstall --force` under any circumstances.

The in-use check, the limit of uninstalls to system apps and the restart check (`--reboot-check`) were tried on a simulated phone only: they are not yet confirmed on a real phone.

If a user insists on a blacklisted package, the answer is still no: critical packages are never disabled, uninstalled, or modified, and the engine has no override.

---

## 6. Recovery guide

| Scenario | What happened | Recovery |
|---|---|---|
| You disabled an app and want it back | `pm disable-user --user 0 <pkg>` | `adb shell pm enable --user 0 <pkg>` (or engine `--restore --package <pkg>`) |
| You uninstalled with `-k` and want data back | `pm uninstall -k --user 0 <pkg>` | Reinstall for user 0 (`--restore --package <pkg>` does it); `/data/user/0/<pkg>` is preserved so the app resumes with accounts/settings |
| You disabled something and the UI broke | A system UI component was disabled | Boot into safe mode or use `adb shell cmd package enable <pkg>` / `install-existing` |
| The phone does not start properly after a change | A package the phone needs was turned off | While adb still answers: engine `--restore`. Otherwise use your OEM's recovery; a factory reset brings back every system app, because `/system` is never touched. To find this out while the cable is still connected, run the change with `--reboot-check` |
| You want to undo everything | Multiple packages debloated | Restore each run's snapshot via `--restore <SNAPSHOT>` (`--list-snapshots` lists them). Single packages: `--restore --package <pkg>`, or `--restore --pick` (interactive menu option `9`, Pick packages to restore) for a checklist of what is uninstalled or disabled now |

### Emergency rollback commands

```bash
# Re-enable a single disabled app
adb shell pm enable --user 0 <package>

# Restore a single uninstalled app
adb shell cmd package install-existing <package>

# Reinstall a package for user 0 (keeps -k preserved data)
adb shell cmd package install-existing --user 0 <package>

# List disabled packages to find what to restore
adb shell pm list packages -d

# List all packages for user 0
adb shell pm list packages --user 0

# Full engine snapshot rollback
python cli/src/debloat_engine.py --restore <SNAPSHOT_FILENAME>

# One package with the engine, no snapshot needed (install for the user, then enable)
python cli/src/debloat_engine.py --restore --package <package>

# A checklist of the packages that are uninstalled or disabled now
python cli/src/debloat_engine.py --restore --pick
```

### Rollback command

The engine provides `python cli/src/debloat_engine.py --restore <SNAPSHOT_FILENAME>` to put each package of a snapshot back, without a factory reset. Every debloat action recommended by an AI agent must be reversible using this path. Before it restores a snapshot that is not known to be the connected phone's (it does not hold both the serial number and the model of that phone), the engine says which phone the snapshot was taken on. It then names the connected phone, or says that the snapshot names its phone only by an address or a name that another phone can have now, and asks `Restore it to this phone?`. Without a terminal it changes nothing unless `--yes` is passed. `--yes` also answers the question at a terminal, so pass it only when the snapshot is meant for this phone: another phone's snapshot switches on what was switched off on this one.

If a package broke something, restore it first. Then report it with the form [A package broke something](https://github.com/Rovoxia/AI-Phone-Debloater/issues/new?template=package_broke_something.yml), so the rule for that package can be corrected. Leave out the phone's serial number.

---

## Golden rules (non-negotiable)

1. **Personal files protected.** Never delete, modify, or move SMS, contacts, photos, app data, call logs, or personal files. Commands target packages and system state only.
2. **Dry-run first.** Every debloat command is verified with `--dry-run` before executing. If anything looks risky, ask for confirmation instead of proceeding.
3. **Every change has a way back.** The engine writes a snapshot before each disable or uninstall (unless `--no-backup` is passed), `--restore` puts those packages back, and an uninstall is limited to system apps, which restore can bring back.
4. **User data is sacred.** Data lives under `/data/user/0`; system state lives under `/system`, `/vendor`. You only touch the user partition where specified (`--user 0`, or the user passed with `--user N`).
5. **Blacklist is absolute.** Critical packages are protected by code-level checks and are never removed, disabled, or modified; the engine has no override.