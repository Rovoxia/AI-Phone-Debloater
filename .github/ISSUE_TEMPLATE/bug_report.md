---
name: Bug Report
about: Report a problem with the debloat engine, OEM rules, or launchers
title: "[Bug] <short description>"
labels: ["bug"]
assignees: ""
---

## 🐛 Bug Report

### What happened?
Clear and concise description of the bug.

### What did you expect to happen?

### How to reproduce (steps)
1. 
2. 
3. 

### Environment
- **OS (PC):** Windows 10/11, macOS, Linux distro
- **Tool version (output of `--version`):** `python cli/src/debloat_engine.py --version`, or after the one-line installer `bash ~/.ai-phone-debloater/bin/debloat.sh --version` (Windows: `& "$HOME\.ai-phone-debloater\bin\debloat.bat" --version`) →
- **Python version:** `python --version` →
- **ADB version:** `adb version` →
- **Phone manufacturer / model:** e.g. Samsung Galaxy S24, Xiaomi 14
- **Android version / skin:** e.g. Android 14, One UI 6
- **Launcher used:** `cli\bin\debloat.bat` / `bash cli/bin/debloat.sh` / `python cli/src/debloat_engine.py`

### Device state
- USB debugging authorized: yes/no
- Device rooted: yes/no
- Bootloader unlocked: yes/no

### Logs / output
Paste the command output or attach a log. Run `python cli/src/debloat_engine.py --scan` and include its output: the phone model, the number of rule files loaded, the tier counts and the packages that have a Tier 1-3 rule. Leave out `--verbose`: it adds the phone's serial number and every app on the phone. Remove the serial number from anything else you paste. You can also cut your account name from the path in the line that starts with `Using adb:`.

```
<output here>
```

### Checklist
- [ ] I read [SAFETY_GUIDELINES.md](https://github.com/Rovoxia/AI-Phone-Debloater/blob/main/SAFETY_GUIDELINES.md)
- [ ] I searched existing issues to avoid duplicates
- [ ] I included the exact `adb` command that failed (if any)
