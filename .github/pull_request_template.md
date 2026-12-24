- [ ] The base branch of this pull request is `QA`, not `main`.

### Summary
What this pull request changes, and why.

### Checks run locally
The checks of section 3 of [CONTRIBUTING.md](https://github.com/Rovoxia/AI-Phone-Debloater/blob/QA/CONTRIBUTING.md). Tick the ones you ran.
- [ ] Rule validation
- [ ] Web dataset written again and committed (after a change in `cli/rules/`)
- [ ] Unit tests and version check
- [ ] Compile
- [ ] Ruff
- [ ] CLI `--help` and `--dry-run`
- [ ] Shell lint
- [ ] Web type check, tests and build (after a change in `web/`)

### Rule changes only
- OEM, device models and Android versions you verified the packages on:
- OEM coverage, tiers assigned and packages you deliberately excluded:

Do not post the phone's serial number or the list of apps you installed. If you attach a package list, attach the system apps only: `adb shell pm list packages -s --user 0 > scan.txt`.
