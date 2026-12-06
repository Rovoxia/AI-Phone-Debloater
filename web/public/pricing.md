# AI Phone Debloater pricing

Product: AI Phone Debloater
Price: $0. Free and open source under the MIT License.
Editions: one free edition with every feature. There is no paid plan, subscription, account or license key.
Website: https://debloater.rovoxia.com
Source: https://github.com/Rovoxia/AI-Phone-Debloater

## What is included

- ADB debloat engine with no root needed (Python 3.11+, standard library only, nothing to pip-install)
- Interactive CLI menu, USB and wireless ADB, and QR pairing on Android 11+
- Web app at https://debloater.rovoxia.com/app over WebUSB or a local bridge with a per-session token
- 403 curated rules in four tiers: Tier 1 Safe (182), Tier 2 Advanced (72), Tier 3 Extreme (7) and Tier 4 Critical (142, blocked)
- A critical list of system packages that the engine and the bridge refuse to disable or uninstall
- Master AI prompt for coding agents (`prompt/master-prompt.md`), served at https://debloater.rovoxia.com/prompt.md and, as an installable agent skill, at https://debloater.rovoxia.com/skill.md
- One-line installers: `irm https://debloater.rovoxia.com/run.ps1 | iex` (Windows) and `curl -fsSL https://debloater.rovoxia.com/run.sh | bash` (macOS, Linux)
- A JSON restore snapshot before each disable or uninstall (the CLI can skip it with `--no-backup`), and `--restore` to undo it
- No ads, no telemetry, no account
- MIT License: free to use, modify and distribute

## What the tool does and does not do

Changes are made with `pm disable-user` and `pm uninstall -k` for one Android user and can be undone; the system partition is not modified. An uninstall is only run on a system app, because no command brings back any other kind of package; this check is not yet confirmed on a real phone. The tool does not root the phone, unlock the bootloader or flash anything. Official OTA updates keep installing, with one exception: one Tier 3 rule, the Transsion OTA updater (`com.transsion.otaupdate`), stops system updates while it is disabled. The software is provided "as is" under the MIT License, without warranty.
