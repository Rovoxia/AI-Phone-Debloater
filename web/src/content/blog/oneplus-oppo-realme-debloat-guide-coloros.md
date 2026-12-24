---
title: How to debloat OnePlus, Oppo and Realme phones without root
seoTitle: OnePlus, Oppo and Realme Debloat Guide
description: OnePlus, Oppo and Realme phones load the same two rule files. See what each turns off on OxygenOS and ColorOS, how to preview it over ADB, and how to undo it.
answer: >-
  Run AI Phone Debloater over ADB with USB debugging on. OnePlus, Oppo and Realme phones share two rule
  files. One covers logging, diagnostics, HeyTap push and tracking services, the OnePlus Store and Game
  Space. The other covers ColorOS ad feeds, the App Market and HeyTap apps. Preview Tier 1 with a dry
  run, then apply it. A snapshot undoes it.
pubDate: 2026-11-01
updatedDate: 2026-12-21
category: Brand guides
tags: [OnePlus, Oppo, Realme, ColorOS, OxygenOS, HeyTap]
oemIds: [oneplus, bbk]
excludePackagePrefixes: ['com.vivo.', 'com.bbk.']
---

## Which rules does your phone get?

AI Phone Debloater reads the manufacturer name from the phone. A phone that reports **OnePlus**, **Oppo** or **Realme** gets the same two rule files:

- The OnePlus file, written for the shared OxygenOS and ColorOS base.
- The BBK file, which holds the Oppo and Realme rules and the Vivo rules.

Every phone also gets the [universal rules](/oems/universal) for carrier and partner apps and for some of Google's own apps. The table at the top of this page has the counts for each file.

No package appears in both files. A rule for an app that is not installed does nothing, so only part of each file applies to any one phone. The next two sections take the files one at a time.

If a scan reports that no rule file matches the manufacturer, or that the phone did not report its manufacturer, run it again with `--manufacturer oneplus`. The flag sets the manufacturer name for that one run.

## What do the OnePlus rules turn off?

Mostly services you never see. In Tier 1 (Safe):

- **Logging and diagnostics:** OnePlus LogKit, OEM LogKit, OPBugreport Lite, OnePlus Diagnostics, OPlus Diagnostics (Postman Service) and the OnePlus ODM diagnostic services.
- **Push and tracking:** OnePlus Push Service and HeyTap User Habit Analysis.
- **Games:** OnePlus Games (Game Space).
- **Promotions:** OnePlus Store and Red Cable Club.

In Tier 2 (Advanced): HeyTap Cloud, HeyTap Account (User Center), HeyTap Mobile Cloud Push Service, HeyTap OpenID, the HeyTap lock screen pictorial, Zen Mode and COSA Game Acceleration. With COSA Game Acceleration off, the Games app no longer detects games and games can drop to a lower refresh rate.

**What you may notice after Tier 1:** the Game Space overlay no longer appears in games, and the OnePlus Store and Red Cable Club apps are off. The rule file says OnePlus Push Service is used mainly for marketing and system update announcements, so those announcements can stop too. The system updater itself has no removal rule.

Think before Tier 2. HeyTap Account is the sign-in behind HeyTap services, and HeyTap Cloud is a backup service. Leave both on if you back up to it. The rule file says HeyTap Cloud, the App Market, screencasting, PC Connect and Quick device connect can stop working without HeyTap Mobile Cloud Push Service. Leave it on if you use any of them.

Cloud drive features also depend on HeyTap OpenID, HeyTap's advertising identifier. The rule file says they are reported to misbehave without it. If you use them, leave `com.heytap.openid` on.

The HeyTap lock screen pictorial shows the rotating lock screen stories. It is Tier 2 because of its twin in the BBK file, the ColorOS Lockscreen Magazine: the Lock screen settings are reported to become unreachable once that one is off, and this package may behave the same.

## What do the Oppo and Realme rules turn off?

More of it is visible. In Tier 1 (Safe):

- **Ad feed:** HeyTap Global Search, the swipe-down search widget.
- **Stores and bundled apps:** the Oppo and Realme App Market, HeyTap Browser, HeyTap Music and HeyTap Video.
- **Other:** ColorOS Game Space and Oppo Roaming.

In Tier 2 (Advanced): ColorOS Phone Manager, the system cleaner and storage scanner; HeyTap Theme Store; and Smart Assistant (Breeno Feed), the screen to the left of the home screen. With Smart Assistant off, swiping right from the home screen no longer opens that screen. The rule file says the Now Playing notification on the lock screen can stop working without it.

In Tier 3 (Extreme): the ColorOS Lockscreen Magazine, a wallpaper carousel that shows promotional images. The rule file says the Lock screen settings are reported to become unreachable once it is off, so leave it alone unless you accept that. Its twin in the OnePlus file, the HeyTap lock screen pictorial, is Tier 2 for the same reason.

**What you may notice after Tier 1:** swiping down no longer opens the search widget, and the App Market stops prompting. Apps you installed from the App Market no longer update there, so keep it if you depend on it. Have another browser installed before you turn off HeyTap Browser.

## What is never touched?

Tier 4 (Critical) protects core Android and Google Play services on every phone. It also holds the OnePlus Launcher and OPPO Home, the stock home screens, and the OnePlus phone, messages and contacts apps. The tool refuses those packages, whatever tier or flag you use. See the [protected package list](/oems/critical).

Anything without a rule is counted as Unknown in a scan, and no tier selects it.

## How do you run it?

1. **Turn on USB debugging.** Settings > About phone, tap Build number seven times, then turn on USB debugging in Developer options. If you cannot find Build number, search Settings for it. The bootloader stays locked.
2. **Connect the phone** with a USB data cable and accept the "Allow USB debugging" prompt.
3. **Get the tool.** Clone the repository, or use a one-line installer, which opens a menu:

   ```powershell
   irm https://debloater.rovoxia.com/run.ps1 | iex
   ```

   ```bash
   curl -fsSL https://debloater.rovoxia.com/run.sh | bash
   ```

4. **Scan, preview, apply.** The first two commands change nothing. The third asks you to confirm and saves a snapshot before it disables anything. In the menu these are options 1, 2 and 3.

   ```bash
   python cli/src/debloat_engine.py --scan
   python cli/src/debloat_engine.py --tier 1 --dry-run
   python cli/src/debloat_engine.py --tier 1
   ```

5. **Review Tier 2 separately.** `--tier 2 --dry-run` lists it. To act on part of it, name the packages:

   ```bash
   python cli/src/debloat_engine.py --package com.heytap.themestore --dry-run
   ```

Prefer a browser? The [web app](/app) does the same over WebUSB in Chromium browsers. It asks before every Freeze (its name for disable) and every Uninstall. It has no dry run.

## How do you undo it?

```bash
python cli/src/debloat_engine.py --restore
```

That restores the newest snapshot for the connected phone. `--list-snapshots` shows them all, and the menu has "Restore from a backup" and "Pick packages to restore". By hand, one package comes back with:

```bash
adb shell pm enable --user 0 com.heytap.market
```

The tool changes package state for your user. It does not root the phone, unlock the bootloader or write to the system partition, so a factory reset puts every app back.

## Where to go next

- Package lists: [OnePlus](/oems/oneplus) and [Oppo, Vivo and Realme](/oems/bbk).
- [What the safety tiers mean](/blog/adb-debloat-safety-tiers-explained).
- [How to debloat Vivo and iQOO phones](/blog/vivo-iqoo-debloat-guide-funtouchos), which use the BBK file as well.
- [Wireless ADB setup](/blog/wireless-adb-debloat-setup-android-11).
