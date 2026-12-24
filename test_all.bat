@echo off
setlocal EnableDelayedExpansion

echo ======================================================================
echo    AI-Phone-Debloater - Full Repo Pre-Flight / Local CI Suite
echo ======================================================================
echo.

set "FAIL_COUNT=0"
set "SKIP_COUNT=0"
set "STEP=1"

:: --- Step 1: Python Syntax Compile ---
echo [%STEP%] Compiling Python sources...
python -m compileall -q cli
if %ERRORLEVEL% neq 0 (
    echo [FAIL] Python syntax check failed!
    set /a FAIL_COUNT+=1
) else (
    echo [PASS] Python bytecode compiled clean.
)
set /a STEP+=1
echo.

:: --- Step 2: Ruff Linter (same scope as CI) ---
:: "python -m ruff", not the ruff on PATH: that one can be another version and report other errors.
echo [%STEP%] Running Ruff linter (CI runs ruff 0.17.6)...
python -m ruff --version 2>nul
if %ERRORLEVEL% neq 0 (
    echo [WARN] ruff is not installed for this Python - skipping lint. Install with: python -m pip install ruff==0.17.6
    set /a SKIP_COUNT+=1
) else (
    python -m ruff check cli
    if !ERRORLEVEL! neq 0 (
        echo [FAIL] Ruff linter found errors!
        set /a FAIL_COUNT+=1
    ) else (
        echo [PASS] Zero lint errors.
    )
)
set /a STEP+=1
echo.

:: --- Step 3: Rules & Blacklist Validation ---
echo [%STEP%] Validating OEM rules and critical blacklist...
python cli\tests\validate_rules.py
if %ERRORLEVEL% neq 0 (
    echo [FAIL] Rule validation failed!
    set /a FAIL_COUNT+=1
) else (
    echo [PASS] Rules valid, zero collisions with critical packages.
)
set /a STEP+=1
echo.

:: --- Step 4: Web Dataset (same check as CI; the unit tests read this file) ---
:: --quiet: git must not open its pager in the middle of the run. core.safecrlf=false: no warning of git about
:: line endings in the middle of the run (the generator writes LF on every system).
echo [%STEP%] Checking that the web dataset matches the rule files...
git rev-parse --is-inside-work-tree >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [WARN] git not found on PATH, or this folder is not a git checkout - skipping the dataset check.
    set /a SKIP_COUNT+=1
) else (
    python cli\generate_rules_dataset.py && git -c core.safecrlf=false diff --quiet web/src/data/rules-dataset.json
    if !ERRORLEVEL! neq 0 (
        echo [FAIL] The regenerated web/src/data/rules-dataset.json differs from the file in git, or the generator failed. Commit the regenerated file.
        set /a FAIL_COUNT+=1
    ) else (
        echo [PASS] Web dataset matches the rule files.
    )
)
set /a STEP+=1
echo.

:: --- Step 5: Python Test Suites (same as CI) ---
echo [%STEP%] Running unit tests...
python -m unittest discover -s cli\tests -b
if %ERRORLEVEL% neq 0 (
    echo [FAIL] Unit tests failed!
    set /a FAIL_COUNT+=1
) else (
    echo [PASS] Unit tests passed.
)
python cli\sync_version.py --check
if %ERRORLEVEL% neq 0 (
    echo [FAIL] Version drift detected!
    set /a FAIL_COUNT+=1
) else (
    echo [PASS] No version drift.
)
set /a STEP+=1
echo.

:: --- Step 6: Engine Help Smoke Test ---
echo [%STEP%] Smoke testing CLI engine (--help and --version)...
python cli\src\debloat_engine.py --help >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [FAIL] CLI --help failed!
    set /a FAIL_COUNT+=1
) else (
    echo [PASS] CLI --help works.
)

python cli\src\debloat_engine.py --version >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [FAIL] CLI --version failed!
    set /a FAIL_COUNT+=1
) else (
    echo [PASS] CLI --version works.
)
set /a STEP+=1
echo.

:: --- Step 7: Launcher Smoke Test ---
:: Its output is not hidden: without Python 3.11 or newer the launcher asks before it installs one.
echo [%STEP%] Smoke testing Windows launcher (cli\bin\debloat.bat)...
call cli\bin\debloat.bat --version
if %ERRORLEVEL% neq 0 (
    echo [FAIL] Launcher failed!
    set /a FAIL_COUNT+=1
) else (
    echo [PASS] Launcher executed cleanly.
)
set /a STEP+=1
echo.

:: --- Step 8: Version Consistency Check ---
echo [%STEP%] Checking VERSION file consistency...
python -c "import pathlib, sys; sys.path.insert(0, 'cli/src'); import debloat_engine as e; vf = pathlib.Path('VERSION').read_text('utf-8').strip(); assert e.__version__ == vf, f'Mismatch: engine={e.__version__} file={vf}'; print(f'Consistent: v{vf}')"
if %ERRORLEVEL% neq 0 (
    echo [FAIL] Version mismatch between VERSION file and engine!
    set /a FAIL_COUNT+=1
) else (
    echo [PASS] Version consistent across files.
)
set /a STEP+=1
echo.

:: --- Step 9: Web Dashboard Build ---
echo [%STEP%] Building Astro web dashboard...
where npm >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [WARN] npm not found on PATH - skipping web build.
    set /a SKIP_COUNT+=1
) else if not exist "web\node_modules" (
    echo [WARN] web\node_modules not found - skipping web build. Install the dependencies with: npm --prefix web ci
    set /a SKIP_COUNT+=1
) else (
    pushd web
    call npm run build
    if !ERRORLEVEL! neq 0 (
        echo [FAIL] Web build failed!
        set /a FAIL_COUNT+=1
    ) else (
        echo [PASS] Web dashboard built successfully.
    )
    popd
)
echo.

:: --- Summary ---
echo ======================================================================
if !FAIL_COUNT! neq 0 (
    echo    FAILED: !FAIL_COUNT! checks failed. See output above.
    echo ======================================================================
    exit /b 1
) else if !SKIP_COUNT! neq 0 (
    echo    NOT ALL CHECKS RAN - steps skipped: !SKIP_COUNT!. No check that ran failed. See the [WARN] lines above.
    echo ======================================================================
    exit /b 0
) else (
    echo    ALL CHECKS PASSED - Repo is clean and ready to commit/push!
    echo ======================================================================
    exit /b 0
)
