@echo off
setlocal EnableDelayedExpansion

set "BIN_DIR=%~dp0"
set "CLI_DIR=%BIN_DIR%.."
set "ROOT_DIR=%BIN_DIR%..\.."

:: Installed flat layout (VERSION beside bin\) first, then the repo root.
:: Paths stay quoted inside ( ) blocks: an unquoted ")" from a folder like "name (1)" ends the block.
:: pushd, not cd: the checks below run in the tool's folder, because cmd, "where" and "python -c" all look in
:: the current folder first. popd returns to the user's folder before the engine starts.
if exist "%CLI_DIR%\VERSION" (
    set /p APP_VERSION=<"%CLI_DIR%\VERSION"
    pushd "%CLI_DIR%"
) else if exist "%ROOT_DIR%\VERSION" (
    set /p APP_VERSION=<"%ROOT_DIR%\VERSION"
    pushd "%ROOT_DIR%"
) else (
    echo [ERROR] VERSION file not found at "%CLI_DIR%\VERSION" or "%ROOT_DIR%\VERSION"
    exit /b 1
)

title AI-Phone-Debloater v%APP_VERSION%
echo ========================================================
echo   AI-Phone-Debloater v%APP_VERSION% (No Root - Safe Debloat)
echo ========================================================
echo.

:: Detect Python 3.11+
set "PY="
if exist "%CLI_DIR%\tools\python\python.exe" set "PY=%CLI_DIR%\tools\python\python.exe"
if not defined PY (
    for %%p in (python python3 py) do (
        if not defined PY (
            %%p -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
            if not errorlevel 1 set "PY=%%p"
        )
    )
)
:: If Python is not found, offer to install it via PowerShell.
:: The answer defaults to Y: set /p keeps the value at Enter and at end of input, so a run without a console installs.
if not defined PY (
    echo [INFO] Python 3.11 or newer was not found.
    echo [INFO] This launcher can download the Python 3.12.7 installer from python.org and run it.
    echo [INFO] The installer puts Python into your user profile and adds it to your PATH. Windows may ask for permission.
    set "INSTALL_PY=Y"
    set /p "INSTALL_PY=Install Python 3.12.7 now? [Y/n] "
    echo.
    if /i not "!INSTALL_PY:~0,1!"=="y" (
        echo [INFO] Python was not installed.
        echo [INFO] Install Python 3.11 or newer from https://www.python.org/downloads/ and start the tool again in a new terminal window.
        pause
        exit /b 1
    )
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
        "$ErrorActionPreference = 'Stop';" ^
        "$installer = Join-Path $env:TEMP 'python-installer.exe';" ^
        "$url = 'https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe';" ^
        "Write-Host '[INFO] Downloading official Python 3.12 installer...';" ^
        "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12;" ^
        "(New-Object Net.WebClient).DownloadFile($url, $installer);" ^
        "$sig = Get-AuthenticodeSignature $installer;" ^
        "if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notlike 'CN=Python Software Foundation,*') { Remove-Item $installer -Force; Write-Host '[ERROR] Python installer is not signed by the Python Software Foundation; not running it.'; exit 1 };" ^
        "Write-Host '[INFO] Installing Python silently...';" ^
        "$p = Start-Process -FilePath $installer -ArgumentList '/quiet InstallAllUsers=0 PrependPath=1 Include_test=0' -Wait -PassThru;" ^
        "Remove-Item $installer -Force -ErrorAction SilentlyContinue;" ^
        "if ($p.ExitCode -notin 0, 3010) { Write-Host ('[ERROR] Python installer failed with exit code ' + $p.ExitCode); exit 1 };" ^
        "Write-Host '[OK] Python installation complete.'"
    set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Python\Python312;%LOCALAPPDATA%\Programs\Python\Python312\Scripts"
    for %%p in (python python3 py) do (
        if not defined PY (
            %%p -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
            if not errorlevel 1 set "PY=%%p"
        )
    )
)

if not defined PY (
    echo [ERROR] Python 3.11 or newer could not be found or installed.
    echo Please install Python 3.11 or newer manually from https://www.python.org/downloads/
    pause
    exit /b 1
)
echo [OK] Python runtime: %PY%

:: Lets the engine and the bridge download Android platform-tools into the tools folder beside bin\ when a
:: command needs adb and no working adb is found. A value the user has set is kept: 0 forbids the download.
if not defined AI_PHONE_DEBLOATER_FETCH_ADB set "AI_PHONE_DEBLOATER_FETCH_ADB=1"

:: Launch debloat engine: all arguments pass straight through, none means --interactive.
:: The call stays outside ( ) blocks so an argument containing ")" cannot end one.
:: The engine starts in the folder the user called from, so a relative path in an argument (--packages-from,
:: --report-json, --export-ai) means the file there. NoDefaultCurrentDirectoryInExePath: cmd must not take a
:: "python" that lies in that folder when PY is a bare name.
echo Launching debloat engine...
echo.
set "ENGINE_ARGS=%*"
set "DEFAULT_ARG="
if not defined ENGINE_ARGS set "DEFAULT_ARG=--interactive"
popd
set "NoDefaultCurrentDirectoryInExePath=1"
"%PY%" "%CLI_DIR%\src\debloat_engine.py" %* %DEFAULT_ARG%
set "RC=%ERRORLEVEL%"
echo.
echo ========================================================
echo Debloat engine finished.
echo ========================================================
if not defined ENGINE_ARGS pause
exit /b %RC%
