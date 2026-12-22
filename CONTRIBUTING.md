# Contributing to AI-Phone-Debloater

Thank you for helping make AI-Phone-Debloater safer, broader in OEM coverage, and more efficient. Contributions come primarily in the form of **curated OEM package rules** (JSON files in `cli/rules/`) and improvements to the debloat engine, CLI launchers, and documentation.

Because this tool modifies Android device package state, every contribution is reviewed for safety first. Please read [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md) before submitting.

---

## 1. How to contribute new OEM package rules

OEM-specific bloat lists live in `cli/rules/`. Each file is a JSON rule set describing packages that are safe to disable or uninstall for a given manufacturer or device family.

### Steps

1. **Fork the repo**, clone your fork and create a feature branch from the project's `QA` branch. A fresh clone holds only the local branch `main`, and a fork can lack `QA`, so fetch `QA` from the project:
   ```bash
   git remote add upstream https://github.com/Rovoxia/AI-Phone-Debloater.git
   git fetch upstream QA
   git checkout -b add/oem-<vendor>-rules --no-track upstream/QA
   ```
   If `git remote -v` already lists the project's repository as `upstream`, leave the first command out.
2. **Add or update a rule file** in `cli/rules/` named `<vendor>-<skin>.json` (lowercase, hyphenated), e.g. `cli/rules/motorola.json` or `cli/rules/sony-xperia.json`.
3. **Follow the rule JSON schema** below. Every package entry must include `package`, `tier`, `category` and a descriptive `description`. A Tier 2 or Tier 3 entry must also say in `breaks` what the user loses.
4. **Never include blacklisted/critical packages.** Cross-check against `cli/rules/critical-do-not-touch.json` and the Tier-4 table in [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md). The CI validation test rejects any rule that references a critical package.
5. **Provide evidence.** In your pull request, list the OEM, device models, and Android versions you verified the package on. A new rule also needs proof that its package exists: the line that `adb shell pm list packages -f -u --user 0 <package>` prints for the package on a phone, or a link to the package's page in an app store. The rule request form asks for it too. If you attach a package list, attach the system apps only:
   ```bash
   adb shell pm list packages -s --user 0 > scan.txt
   ```
   Do not post the phone's serial number or the list of apps you installed: the project needs neither.
6. **Run validation locally** (see section 3) before opening the PR, and update what [a rule change also needs](#a-rule-change-also-needs).
7. **Open a pull request** describing the OEM coverage, tiers assigned, and any packages you deliberately excluded.

Not ready to open a pull request? Use an issue form instead: [request a rule](https://github.com/Rovoxia/AI-Phone-Debloater/issues/new?template=package_rule_request.yml), or report that [a package broke something](https://github.com/Rovoxia/AI-Phone-Debloater/issues/new?template=package_broke_something.yml) so its rule can be corrected. Both require the device details from step 5.

### A rule change also needs

- **The web dataset.** Run `python cli/generate_rules_dataset.py` and commit `web/src/data/rules-dataset.json` with your rules (check 2 of section 3). CI fails when that file does not match `cli/rules/`.
- **The counts in the documents.** Run `python cli/generate_rules_dataset.py --docs`: it writes the dataset and then the counts into these places:
  - `README.md`: the "Curated Rules" badge (total), the Executive Summary (Tier 4), the 4-Tier Safety Model table (each tier), the OEM Coverage Matrix (each file) and the "Total" line under it (total, Tiers 1 to 3 together, Tier 4).
  - `web/public/llms.txt` and `web/public/pricing.md`: the total and each tier.
  - `web/public/llms-full.txt`: "Key facts" (total, each tier, Tiers 1 to 3 together), the tier table of section 2, and the table of section 5 (each file, with its split by tier).

  With `--docs` the script writes a place only when its lines have the form that it knows. Otherwise it leaves the place as it is, names the document and the pattern, and exits with code 1: write those counts by hand, and if a line has a new form, update its pattern in `cli/generate_rules_dataset.py`. It does not write the protected list of `web/public/llms-full.txt`, and it does not add the row of a new rule file: while a table of rule files lacks that row, the script leaves the rows of that table as they are and exits with code 1.

  After check 2, the unit tests fail for a stale number in these places (`cli/tests/test_docs.py`): they compare the total, the count of each tier and the count of each file with the rule files. For any other number on a line about rules they know at most that a number of `50` or more, written without backquotes, must be some current count, so a count that you add in a new place or in a new form needs your own look.
- **The protected list.** The list in section 4 of `web/public/llms-full.txt` must hold the same packages as `cli/rules/critical-do-not-touch.json`. After check 2, the unit tests fail when the two differ.
- **A new rule file** also needs:
  - An entry in `COPY` in `web/src/data/brands.ts`, under the file's `oemId` in the dataset, with the `manufacturers` words that load the file. The unit tests fail without it. A header `manufacturer` of more than one word first needs a one-word `oemId` in `OEM_MAP` in `cli/generate_rules_dataset.py`. Add the `oemId` to `ORDER` in `brands.ts` too, or the site lists the brand after the protected list.
  - A row in the OEM Coverage Matrix of `README.md` and in the table of section 5 of `web/public/llms-full.txt`, and the number of rule files there (the README's "Total" line and the first sentence of section 5). After check 2, the unit tests fail when a row or the number of rule files is missing or stale.
  - A line in the "Rule files" list of `prompt/master-prompt.md`, and for a new brand its name in the lists of brands: the sentence that starts with "It covers" in `web/public/llms.txt`, "Key facts" in `web/public/llms-full.txt` and the answer about OEM rules in `web/src/data/faq.ts`. No test notices when this point is left out.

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
| `breaks` | string | Tier 2 and Tier 3: **Yes**<br>Tier 1: Optional | One sentence about what the user loses while the package is off. The plan shows it under the package. The web app's confirmation dialog shows it too, for a Freeze or an Uninstall. The site's rule lists (`/oems` and the brand pages) show it under the description, after "While it is off:". Printable text of at most `140` characters that ends with a period, with no space at either end; a JSON `null` is rejected. |
| `safe_to_remove` | boolean | Optional | `true` if safe to disable or uninstall for user 0. |
| `recommended_action` | string | Optional | `disable` (preferred) or `uninstall`. The CLI and the web app do not use it; the site's package lists show it as the "suggested action". |

Two optional fields belong to the file header, beside `manufacturer`:

| Field | Type | Description |
|---|---|---|
| `applies_to` | list of strings | The brands whose phones load this file. Each entry is one lowercase word, listed once. The engine compares it with the first word of the phone's `ro.product.manufacturer`, after mapping `redmi` and `poco` to `xiaomi` and `iqoo` to `vivo`, so write `xiaomi` or `vivo`, not the three words it maps. Without the field, the file loads when that word appears in the file name or in the header's `manufacturer` or `name`. |
| `setup` | list of strings | Steps a user must take on the phone before adb can change packages on this brand, one short sentence each. `cli/generate_rules_dataset.py` copies them to the web dataset, and the web app shows them under "How to turn on USB debugging" for that brand. The site shows them on the brand page too, under "On the phone first". For a phone that loads the file, the CLI prints them after a disable or an uninstall in which every change failed, unless the run stopped early or `--quiet` is set. |

The validator (`python cli/tests/validate_rules.py`) fails on a Tier 2 or Tier 3 entry without `breaks`, on a `breaks` value that is not one printable sentence as described above, on an `applies_to` or `setup` that is not a non-empty list of non-empty strings without repeats, and on an `applies_to` entry that is not one lowercase word or is a word the engine maps to another brand. It also fails on a file whose header has neither `name` nor `description`, on an entry without `package` or `description`, on a `name` or `description` that is not printable text on one line, on a package id that is not a valid package name, on a `tier` other than `1`, `2` or `3`, on a `category` other than the six above, on a `recommended_action` other than `disable` or `uninstall` (`never` in the protected file), on a `safe_to_remove` that is not `true` or `false`, on a `tier` in the protected file, and on a package that another rule file or the protected list already holds.

Entries in `critical-do-not-touch.json` carry no `tier` field and are treated as Tier 4. They use `"recommended_action": "never"` and carry an extra `severity` key (e.g. `"CRITICAL_BRICK_RISK"`).

---

## 3. Local Validation & Testing

Before submitting a pull request, run the automated test suite locally. Where the command `python` is missing, as on macOS, Debian and Ubuntu without extra packages, or where pip refuses to install into the system Python, make a virtual environment with Python 3.11 or newer first: `python3 -m venv .venv`, then `. .venv/bin/activate`. On Debian and Ubuntu this needs the package `python3-venv`. Inside the environment the `python` commands below work as written.

```bash
# 1. Run Rule Validation Test (Checks JSON syntax, structure, and 0 collisions with Critical Blacklist)
python cli/tests/validate_rules.py

# 2. Write the web dataset again from cli/rules/*.json (after a change in cli/rules/*; the unit tests of check 3 read this file)
python cli/generate_rules_dataset.py
git diff --exit-code web/src/data/rules-dataset.json   # prints the change and exits with 1 until you commit the dataset with your rules

# 3. Run all unit tests (engine, connection, bridge server, launchers, one-click shell scripts, version SSOT) and the version check
python -m unittest discover -s cli/tests -b   # -b, as in CI: prints the output of failing tests only
python cli/sync_version.py --check   # after changing VERSION, run: python cli/sync_version.py (the check also needs a section with an entry for the version in CHANGELOG.md, which is written by hand)
# Single test:
python -m unittest discover -s cli/tests -k test_package_validation

# 4. Compile Python Sources (syntax check)
python -m compileall -q cli

# 5. Lint Python (ruff, the version that CI uses)
python -m pip install ruff==0.17.6 && python -m ruff check cli

# 6. Test CLI Engine Simulation
python cli/src/debloat_engine.py --help
python cli/src/debloat_engine.py --dry-run --tier 1   # needs a phone with USB debugging; without one it ends with an error

# 7. Lint the Shell Launcher and the one-click shell scripts (Linux/macOS)
bash -n cli/bin/debloat.sh
shellcheck cli/bin/debloat.sh web/public/run.sh web/public/bridge.sh

# 8. Check, test and build the Web Dashboard (if web files modified)
npm --prefix web ci   # once: installs the packages that the checks and the build need
(cd web && npx astro sync && npx tsc --noEmit)   # type check
npm --prefix web test   # the web app's copy of the safety rules, on the cases of cli/tests/safety_cases.json
npm --prefix web run build
```

These checks, except the `--dry-run` call of check 6 and the `bash -n` call of check 7, run automatically in GitHub Actions CI on Ubuntu, Windows, and macOS, across the `lint`, `validate`, `test` and `web-test` jobs; the `security` job scans for secrets and runs `npm audit`. The `lint` and `validate` jobs run Python 3.11, the oldest version that the tool supports. The `test` job runs Python 3.13 on Ubuntu, 3.12 on Windows (`debloat.bat` offers to install a Python 3.12) and 3.14 on macOS. The `web-test` job runs Node 22. On its Windows leg, the `test` job also starts `debloat.bat` from a folder laid out as the one-click commands lay it out, runs `test_all.bat`, and parses `run.ps1` and `bridge.ps1` with Windows PowerShell 5.1. On that leg the unit tests also run `run.ps1`, against an archive of the checkout. The `web-test` job also fails when a built page holds an id twice, or when an internal link leads to no file of the built site or to an id that the built page it leads to does not have. No command above runs this check.

In check 3, the unit tests of `cli/bin/debloat.sh`, `web/public/run.sh` and `web/public/bridge.sh` are skipped on Windows: they start the scripts under bash with stand-ins for Python, `sudo`, the package managers and the browser, and use no network. The tests of `run.sh` and `bridge.sh` need `curl` and `unzip`; a test is skipped when a tool it needs is not installed. `cli/tests/test_launcher_windows.py` starts a copy of `cli\bin\debloat.bat` with cmd.exe, with and without a console, and types the answers to its question at that console. These tests run on Windows only and install nothing. The tests of the file that read the launcher run on every system. The tests of `web/public/run.ps1` in `cli/tests/test_installers.py` run on Windows only too: Windows PowerShell runs the script against an archive that the test serves on 127.0.0.1, and the script installs into a folder of the test.

On Windows, start `test_all.bat` from the repository root to run most of these checks in one command: checks 1 to 4, check 5 with the `ruff` that is installed for the `python` on the `PATH` (`python -m ruff`; the script does not install version 0.17.6), the `--help` call of check 6, and the build of check 8 (not its `npm ci`, its type check or its tests). The script does not run the `--dry-run` call or check 7. It runs check 2 before the unit tests, which read the dataset: after a change in `cli/rules/` that changes the dataset, the script fails until the regenerated dataset is staged or committed. It skips check 5 when `ruff` is not installed for that Python, check 2 when `git` is not on the `PATH` or the folder is no git checkout, and the build when `npm` is not on the `PATH` or `web\node_modules` is missing. For each skip it prints a `[WARN]` line, and when no check fails it then reports `NOT ALL CHECKS RAN` in place of `ALL CHECKS PASSED`, with exit code `0`. It also starts the launcher with `cli\bin\debloat.bat --version` and shows its output: without Python 3.11 or newer the launcher asks before it installs one, and `--version` downloads no Android platform-tools.

### Changelog and releases

The release workflow (`.github/workflows/release.yml`) creates a GitHub release `v<VERSION>` when a push to `main` changes the root `VERSION` file, or on manual dispatch. The notes of the release are the section of `CHANGELOG.md` for that version (`python cli/sync_version.py --release-notes` prints them). The workflow does not edit `CHANGELOG.md`: add your entry under `## [Unreleased]` in `CHANGELOG.md` by hand in the same pull request.

A pull request to `main` gets two more checks in CI. CI fails when a file under `cli/src`, `cli/rules` or `cli/bin` differs from `main` and `VERSION` does not: the one-click commands install the head of `main`, so a change of the tool needs a new version. CI also fails when the pull request changes `VERSION` while `## [Unreleased]` in `CHANGELOG.md` still lists an entry (a line that starts with `- `). A pull request to `QA` and a push to `main` do not get these two checks.

To release:

1. Edit `VERSION`.
2. Run `python cli/sync_version.py`. It writes the version into the files that repeat it, and the two rows of the Supported Versions table in `SECURITY.md`; `python cli/sync_version.py --check` fails when one of them does not match `VERSION`.
3. Move the `## [Unreleased]` entries in `CHANGELOG.md` under a new heading `## [<VERSION>] - <date>`. Without an entry there, `python cli/sync_version.py --check` fails, and so does the release workflow. CI fails on the pull request to `main` while an entry is left under `## [Unreleased]`.
4. Merge to `main`.

If a release run fails, repair the cause on `main`, then start the workflow by hand (manual dispatch): a push that leaves `VERSION` unchanged does not start it, and a re-run of the failed run uses the commit of that run, without the repair. On GitHub, choose Actions, "Release", "Run workflow" and the branch `main`, or run `gh workflow run release.yml --ref main`; a start from another branch creates no release.

---

## 4. Safety Guidelines for Proposing Package Rules

### Safety Tier Assignment

- **Tier 1 (Safe Bloat — Default):** Carrier apps, preloaded sponsor apps (Netflix, Facebook, Amazon, LinkedIn), OEM ad daemons (`com.miui.msa.global`), telemetry, and OEM extras nobody needs (Bixby, AR Emoji, game hubs). A package belongs here only if turning it off costs no core OS feature; if it costs the user anything else, say so in `breaks`.
- **Tier 2 (Advanced Debloat):** Optional OEM or Google features some users rely on: wallets and Samsung Pass, DeX, Link to Windows, theme stores, Android Auto, Digital Wellbeing, accessibility services, OEM accounts/cloud, stock notes/recorder/file apps. Safe to disable if the user does not use that feature.
- **Tier 3 (Extreme):** Packages whose removal costs something real even for users who never open them, such as the Transsion OTA updater (`com.transsion.otaupdate`, no system updates), Galaxy Store (Samsung Wallet stops working without it) and Pixel Device Health Services (battery time estimates stop). Stock home screens (launchers), phone, SMS and contacts apps and a brand's own keyboard are Tier 4 and must not be added to OEM files.
- **Tier 4 (Critical Core — HARD BLOCKED):** Never propose packages in `cli/rules/critical-do-not-touch.json` or core Android subsystems (`com.android.systemui`, telephony stack, keystore, package installer).

### Data Preservation Invariants

- All package modifications must use `pm disable-user --user N` or `pm uninstall -k --user N`, where `N` is `0` unless the user passes `--user N`.
- Direct file deletion (`rm -rf`) and `pm uninstall` without `-k` are strictly prohibited.
- Every action must be reversible via `pm enable`, `cmd package install-existing` or `python cli/src/debloat_engine.py --restore <SNAPSHOT>`. This is why the engine uninstalls only system apps.

---

## 5. Submitting a Pull Request

1. Ensure your branch is up to date with the project's `QA` branch (`git fetch upstream QA`, then `git merge upstream/QA`; step 1 of section 1 adds the remote `upstream`) and open the pull request against `QA` (QA is merged to `main`).
2. Run `python cli/tests/validate_rules.py` locally and verify output shows `Zero collisions`.
3. Open a pull request with a descriptive title and summary of changes.
4. A maintainer will review your rules for OEM accuracy, tier classification, and safety invariants.

---

## Code of Conduct

Be respectful, prioritize device safety over aggressiveness, and when in doubt about an unknown package, classify it cautiously or leave it untouched. Changes must stay non-destructive and reversible. That is what the snapshot before a change, the restore, the protected list and the limit of uninstalls to system apps are for.
