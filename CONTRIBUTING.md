# Contributing to AI-Phone-Debloater

Thank you for helping make AI-Phone-Debloater safer, broader in OEM coverage, and more efficient. Contributions come primarily in the form of **curated OEM package rules** (JSON files in `cli/rules/`) and improvements to the debloat engine, CLI launchers, and documentation.

Because this tool modifies Android device package state, every contribution is reviewed for safety first. Please read [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md) before submitting.

---

## 1. How to contribute new OEM package rules

OEM-specific bloat lists live in `cli/rules/`. Each file is a JSON rule set describing packages that are safe to disable or uninstall for a given manufacturer or device family.

### Steps

1. **Fork the repo** and create a feature branch from `QA`: `git checkout -b add/oem-<vendor>-rules QA`.
2. **Add or update a rule file** in `cli/rules/` named `<vendor>-<skin>.json` (lowercase, hyphenated), e.g. `cli/rules/motorola.json` or `cli/rules/sony-xperia.json`.
3. **Follow the rule JSON schema** below. Every package entry must include `package`, `tier`, `category` and a descriptive `description`. A Tier 2 or Tier 3 entry must also say in `breaks` what the user loses.
4. **Never include blacklisted/critical packages.** Cross-check against `cli/rules/critical-do-not-touch.json` and the Tier-4 table in [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md). The CI validation test rejects any rule that references a critical package.
5. **Provide evidence.** In your pull request, list the OEM, device models, and Android versions you verified the package on. If you attach a package list, attach the system apps only:
   ```bash
   adb shell pm list packages -s --user 0 > scan.txt
   ```
   Do not post the phone's serial number or the list of apps you installed: the project needs neither.
6. **Run validation locally** (see section 3) before opening the PR.
7. **Open a pull request** describing the OEM coverage, tiers assigned, and any packages you deliberately excluded.

Not ready to open a pull request? Use an issue form instead: [request a rule](https://github.com/Rovoxia/AI-Phone-Debloater/issues/new?template=package_rule_request.yml), or report that [a package broke something](https://github.com/Rovoxia/AI-Phone-Debloater/issues/new?template=package_broke_something.yml) so its rule can be corrected. Both require the device details from step 5.

---

## 2. Rule JSON Schema & Field Reference

### Rule File Structure

```json
{
  "manufacturer": "Xiaomi",
  "applies_to": ["xiaomi"],
  "setup": [
    "In Developer options, turn on Install via USB.",
    "In Developer options, turn on USB debugging (Security settings)."
  ],
  "version": "1.0.0",
  "description": "Debloat rules for Xiaomi, Redmi, and POCO smartphones running MIUI or HyperOS.",
  "rule": "xiaomi-miui-hyperos",
  "rules": [
    {
      "package": "com.miui.msa.global",
      "name": "MIUI System Ads (MSA Global)",
      "tier": 1,
      "category": "adware",
      "description": "Core ad-serving background daemon responsible for displaying popups and banners inside System Apps (Themes, Security, File Manager). Disabling it stops this ad service.",
      "safe_to_remove": true,
      "recommended_action": "disable"
    },
    {
      "package": "com.miui.notes",
      "name": "Mi Notes",
      "tier": 2,
      "category": "optional_feature",
      "description": "Default note-taking app. Safe to remove if using Google Keep, Notion, or Obsidian.",
      "breaks": "You lose the Mi Notes app, and notes kept in it cannot be opened until you restore it.",
      "safe_to_remove": true,
      "recommended_action": "uninstall"
    }
  ]
}
```

### Field Reference

| Field | Type | Required | Description |
|---|---|---|---|
| `package` | string | **Yes** | Full Android package identifier (e.g., `com.miui.msa.global`). Validated against package regex. |
| `name` | string | Optional | Human-readable app or service name. Printable text on one line. |
| `tier` | integer | **Yes** | Safety tier: `1` (Safe Bloat), `2` (Advanced), `3` (Extreme). |
| `category` | string | **Yes** | Functional category, one of `bloatware`, `optional_feature`, `telemetry`, `carrier`, `adware` and `voice_assistant`; the `--category` flag filters by it. Choose it by what the user loses: a `telemetry` rule turns off nothing a person uses. |
| `description` | string | **Yes** | Clear explanation of what the app does and why it is classified at this tier. Printable text on one line. |
| `breaks` | string | Tier 2 and Tier 3: **Yes**<br>Tier 1: Optional | One sentence about what the user loses while the package is off. The plan shows it under the package. The web app's confirmation dialog shows it too, for a Freeze or an Uninstall. Printable text of at most `140` characters that ends with a period, with no space at either end; a JSON `null` is rejected. |
| `safe_to_remove` | boolean | Optional | `true` if safe to disable or uninstall for user 0. |
| `recommended_action` | string | Optional | `disable` (preferred) or `uninstall`. |

Two optional fields belong to the file header, beside `manufacturer`:

| Field | Type | Description |
|---|---|---|
| `applies_to` | list of strings | The brands whose phones load this file. Each entry is one lowercase word, listed once. The engine compares it with the first word of the phone's `ro.product.manufacturer`, after mapping `redmi` and `poco` to `xiaomi` and `iqoo` to `vivo`, so write `xiaomi` or `vivo`, not the three words it maps. Without the field, the file loads when that word appears in the file name or in the header's `manufacturer` or `name`. |
| `setup` | list of strings | Steps a user must take on the phone before adb can change packages on this brand, one short sentence each. `cli/generate_rules_dataset.py` copies them to the web dataset, and the web app shows them under "How to turn on USB debugging" for that brand. |

The validator (`python cli/tests/validate_rules.py`) fails on a Tier 2 or Tier 3 entry without `breaks`, on a `breaks` value that is not one printable sentence as described above, on an `applies_to` or `setup` that is not a non-empty list of non-empty strings without repeats, and on an `applies_to` entry that is not one lowercase word or is a word the engine maps to another brand. It also fails on a file whose header has neither `name` nor `description`, on an entry without `package` or `description`, on a `name` or `description` that is not printable text on one line, on a package id that is not a valid package name, on a `tier` other than `1`, `2` or `3`, on a `category` other than the six above, on a `tier` in the protected file, and on a package that another rule file or the protected list already holds.

Entries in `critical-do-not-touch.json` carry no `tier` field and are treated as Tier 4. They use `"recommended_action": "never"` and carry an extra `severity` key (e.g. `"CRITICAL_BRICK_RISK"`).

---

## 3. Local Validation & Testing

Before submitting a pull request, run the automated test suite locally:

```bash
# 1. Run Rule Validation Test (Checks JSON syntax, structure, and 0 collisions with Critical Blacklist)
python cli/tests/validate_rules.py

# 2. Write the web dataset again from cli/rules/*.json (after a change in cli/rules/*; the unit tests of check 3 read this file)
python cli/generate_rules_dataset.py
git diff --exit-code web/src/data/rules-dataset.json   # prints the change and exits with 1 until you commit the dataset with your rules

# 3. Run all unit tests (engine, connection, bridge server, version SSOT) and the version check
python -m unittest discover -s cli/tests
python cli/sync_version.py --check   # after changing VERSION, run: python cli/sync_version.py
# Single test:
python -m unittest discover -s cli/tests -k test_package_validation

# 4. Compile Python Sources (syntax check)
python -m compileall -q cli

# 5. Lint Python (ruff, the version that CI uses)
python -m pip install ruff==0.17.6 && python -m ruff check cli

# 6. Test CLI Engine Simulation
python cli/src/debloat_engine.py --help
python cli/src/debloat_engine.py --dry-run --tier 1   # needs a phone with USB debugging; without one it ends with an error

# 7. Lint Shell Launchers (Linux/macOS)
bash -n cli/bin/debloat.sh
shellcheck cli/bin/debloat.sh

# 8. Build Web Dashboard (if web files modified)
npm --prefix web ci   # once: installs the packages that the build needs
npm --prefix web run build
```

These checks run automatically in GitHub Actions CI on Ubuntu, Windows, and macOS (Python 3.11 + Node 22), across the `lint`, `validate`, `test`, `web-test`, and `security` jobs.

On Windows, start `test_all.bat` from the repository root to run most of these checks in one command: checks 1, 3 and 4, check 5 with the `ruff` that is on the `PATH` (the script does not install version 0.17.6), the `--help` call of check 6, and the build of check 8 (not its `npm ci`). The script does not run check 2, the `--dry-run` call or check 7: after a change in `cli/rules/`, run check 2 before the script, because the unit tests read the dataset. It skips check 5 when `ruff` is not on the `PATH` and check 8 when `npm` is not: it prints a `[WARN]` line and still reports `ALL CHECKS PASSED` when no other check fails. It also starts the launcher with `cli\bin\debloat.bat --version`, which downloads Android platform-tools into `cli\tools` when it finds no `adb`.

### Changelog and releases

The release workflow (`.github/workflows/release.yml`) creates a GitHub release `v<VERSION>` when a push to `main` changes the root `VERSION` file, or on manual dispatch. The notes of the release are the section of `CHANGELOG.md` for that version (`python cli/sync_version.py --release-notes` prints them). The workflow does not edit `CHANGELOG.md`: add your entry under `## [Unreleased]` in `CHANGELOG.md` by hand in the same pull request.

To release:

1. Edit `VERSION`.
2. Run `python cli/sync_version.py`.
3. Move the `## [Unreleased]` entries in `CHANGELOG.md` under a new heading `## [<VERSION>] - <date>`. Without an entry there, `python cli/sync_version.py --check` fails, and so does the release workflow.
4. Merge to `main`.

---

## 4. Safety Guidelines for Proposing Package Rules

### Safety Tier Assignment

- **Tier 1 (Safe Bloat — Default):** Carrier apps, preloaded sponsor apps (Netflix, Facebook, Amazon, LinkedIn), OEM ad daemons (`com.miui.msa.global`), telemetry, and OEM extras nobody needs (Bixby, AR Emoji, game hubs, duplicate OEM cloud apps). A package belongs here only if turning it off costs no core OS feature; if it costs the user anything else, say so in `breaks`.
- **Tier 2 (Advanced Debloat):** Optional OEM or Google features some users rely on: wallets and Samsung Pass, DeX, Link to Windows, theme stores, Android Auto, Digital Wellbeing, accessibility services, OEM accounts/cloud, stock notes/recorder/file apps. Safe to disable if the user does not use that feature.
- **Tier 3 (Extreme):** Packages whose removal costs something real even for users who never open them, such as the Transsion OTA updater (`com.transsion.otaupdate`, no system updates), Galaxy Store (Samsung Wallet stops working without it) and Pixel Device Health Services (battery time estimates stop). Stock home screens (launchers), phone, SMS and contacts apps and a brand's own keyboard are Tier 4 and must not be added to OEM files.
- **Tier 4 (Critical Core — HARD BLOCKED):** Never propose packages in `cli/rules/critical-do-not-touch.json` or core Android subsystems (`com.android.systemui`, telephony stack, keystore, package installer).

### Data Preservation Invariants

- All package modifications must use `pm disable-user --user 0` or `pm uninstall -k --user 0`.
- Direct file deletion (`rm -rf`) and `pm uninstall` without `-k` are strictly prohibited.
- Every action must be reversible via `pm enable`, `cmd package install-existing` or `python cli/src/debloat_engine.py --restore <SNAPSHOT>`. This is why the engine uninstalls only system apps.

---

## 5. Submitting a Pull Request

1. Ensure your branch is up to date with `QA` and open the pull request against `QA` (QA is merged to `main`).
2. Run `python cli/tests/validate_rules.py` locally and verify output shows `Zero collisions`.
3. Open a pull request with a descriptive title and summary of changes.
4. A maintainer will review your rules for OEM accuracy, tier classification, and safety invariants.

---

## Code of Conduct

Be respectful, prioritize device safety over aggressiveness, and when in doubt about an unknown package, classify it cautiously or leave it untouched. Changes must stay non-destructive and reversible. That is what the snapshot before a change, the restore, the protected list and the limit of uninstalls to system apps are for.
