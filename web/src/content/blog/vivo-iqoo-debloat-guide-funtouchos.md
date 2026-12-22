---
title: How to debloat Vivo and iQOO phones without root
seoTitle: Vivo and iQOO Debloat Guide (No Root)
description: Turn off Jovi Home, the lock screen poster, V-Appstore and other preinstalled Vivo apps over ADB, without root. The Vivo rules by tier and how to restore them.
answer: >-
  Turn on USB debugging, connect the phone and run AI Phone Debloater. On Vivo and iQOO phones its Tier 1
  rules disable the Jovi assistant, the Jovi Home feed, the lock screen poster, Vivo Global Search,
  V-Appstore, Vivo Browser and EasyShare. Preview the list with a dry run first. A snapshot saved before
  the change lets you restore the apps.
pubDate: 2026-11-01
updatedDate: 2026-12-21
category: Brand guides
tags: [Vivo, iQOO, FuntouchOS, OriginOS, Jovi]
oemIds: [bbk]
excludePackagePrefixes: ['com.coloros.', 'com.heytap.', 'com.oppo.']
---

## Does the tool know Vivo and iQOO phones?

Yes. AI Phone Debloater reads the manufacturer name from the phone. Vivo matches the BBK rule file, which Vivo shares with Oppo, Realme and OnePlus, and iQOO is treated as Vivo. The file is written for FuntouchOS and OriginOS on the Vivo side.

The tool loads the whole file. A rule for an app that is not installed does nothing. This guide leaves out the rules for Oppo and Realme packages and lists the rest. The [BBK package list](/oems/bbk) has all of them.

If a scan reports that no rule file matches your phone, or that the phone did not report its manufacturer, run it again with `--manufacturer vivo`.

## What do the Vivo rules turn off, and what will you notice?

Almost every Vivo rule in Tier 1 (Safe) is something you can see on the phone:

- **Jovi Home (HiBoard).** The feed on the screen to the left of the home screen.
- **Vivo Lockscreen Poster.** The rotating lock screen wallpapers with headlines stop.
- **Vivo Global Search.** The system search bar.
- **Jovi Voice Assistant.** Vivo's own assistant. Keep it if you talk to it.
- **V-Appstore.** Vivo's app store. Apps you installed from it no longer update there, so keep it if you depend on it.
- **Vivo Browser.** Have another browser installed first.
- **Vivo EasyShare.** File transfer between Vivo phones. Keep it if you are about to move to a new Vivo phone.

Tier 2 (Advanced) needs more thought:

- **iTheme.** The theme store. With it off, you can no longer change the theme or add themes, fonts and wallpapers.
- **Vivo Game Center.** The game store, also labelled Game Space, and its floating overlay in games. With it off, it no longer opens and the overlay stops.

Tier 3 (Extreme) is for packages whose loss reaches you even if you never open them. Leave it alone unless you accept that loss:

- **Vivo iManager.** Vivo's phone manager. With it off, its tools stop working: space cleanup, security scan, data usage management, app encryption, battery management and App Clone.

On top of these, the [universal rules](/oems/universal) cover partner and carrier apps that ship on many brands, and some of Google's own apps. The table at the top of this page has the counts.

## What does the tool not touch on a Vivo phone?

- **Tier 4 (Critical):** core Android, Google Play services and the Vivo Launcher, the stock home screen. The tool refuses these packages, whatever tier or flag you use. See the [protected package list](/oems/critical).
- **Anything without a rule:** a scan counts it as Unknown, and no tier selects it.
- **The system itself:** no root, no bootloader unlock, no write to the system partition. The apps stay on the system image and are switched off for your user.

## How do you debloat a Vivo or iQOO phone?

1. **Turn on USB debugging.** Open Settings > About phone and tap Build number seven times. If you cannot find it, search Settings for Build number. Then open Developer options and turn on USB debugging.
2. **Connect the phone** to the computer with a USB data cable. Unlock it and accept the "Allow USB debugging" prompt.
3. **Start the tool.** On Windows, in PowerShell:

   ```powershell
   irm https://debloater.rovoxia.com/run.ps1 | iex
   ```

   On macOS or Linux:

   ```bash
   curl -fsSL https://debloater.rovoxia.com/run.sh | bash
   ```

   Either one downloads the command-line tool and opens a menu.
4. **Choose 1 to scan.** You get a count for each tier, and the Tier 1 to Tier 3 packages with their tier and whether they are enabled.
5. **Choose 2 for a Tier 1 dry run.** It prints what would be disabled and changes nothing.
6. **Choose 3 to apply Tier 1.** Press Enter at the action question to keep the default, disable. The tool shows the list, asks you to confirm, writes a snapshot and then disables the packages. Over USB, it then asks whether to restart the phone to check that it starts. Press Enter to skip the restart.

From a copy of the repository the same three steps are:

```bash
python cli/src/debloat_engine.py --scan
python cli/src/debloat_engine.py --tier 1 --dry-run
python cli/src/debloat_engine.py --tier 1
```

To keep one of the Tier 1 apps, apply the tier and then restore that one package. To turn off a single app and nothing else, name it:

```bash
python cli/src/debloat_engine.py --package com.vivo.magazine --dry-run
```

The [web app](/app) is the other route: it runs in a Chromium browser over WebUSB and shows the same tiers. It asks before every Freeze (its name for disable) and every Uninstall. It has no dry run.

## How do you bring an app back?

The quickest way is the menu: option 8 restores a snapshot and option 9 lets you pick the packages to restore. From the command line:

```bash
python cli/src/debloat_engine.py --restore
python cli/src/debloat_engine.py --list-snapshots
```

`--restore` with no name uses the newest snapshot for the connected phone. Or use ADB directly:

```bash
adb shell pm enable --user 0 com.vivo.appstore
```

A factory reset also switches everything back on, and a system update can switch some packages back on.

## Where to go next

- [Oppo, Vivo and Realme package list](/oems/bbk).
- [What the safety tiers mean](/blog/adb-debloat-safety-tiers-explained).
- [How to debloat OnePlus, Oppo and Realme phones](/blog/oneplus-oppo-realme-debloat-guide-coloros), for the other half of the same rule file.
- [Debloat or factory reset](/blog/debloat-vs-factory-reset).
