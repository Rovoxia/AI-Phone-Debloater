@echo off
setlocal EnableDelayedExpansion

set "BIN_DIR=%~dp0"
set "CLI_DIR=%BIN_DIR%.."
set "ROOT_DIR=%BIN_DIR%..\.."

:: Installed flat layout (VERSION beside bin\) first, then the repo root.
:: Paths stay quoted inside ( ) blocks: an unquoted ")" from a folder like "name (1)" ends the block.
:: pushd, not cd: the checks below run in the tool's folder, because cmd, "where" and "python -c" all look in
:: the current folder first. popd returns to the user's folder before the engine starts.
:: Without VERSION the launcher was started without its folder, for example from inside a ZIP file. The window of a
:: double click must not close before the message is read: "pause", but only at the console (find_console at the end
:: of this file). No pushd has run on that path, so the current folder is still the user's:
:: NoDefaultCurrentDirectoryInExePath keeps cmd.exe from starting a "powershell" that lies there.
if exist "%CLI_DIR%\VERSION" (
    set /p APP_VERSION=<"%CLI_DIR%\VERSION"
    pushd "%CLI_DIR%"
) else if exist "%ROOT_DIR%\VERSION" (
    set /p APP_VERSION=<"%ROOT_DIR%\VERSION"
    pushd "%ROOT_DIR%"
) else (
    echo [ERROR] VERSION file not found at "%CLI_DIR%\VERSION" or "%ROOT_DIR%\VERSION"
    echo [INFO] If you started this launcher from inside a ZIP file, unpack the whole ZIP file first. Then start cli\bin\debloat.bat in the unpacked folder.
    set "NoDefaultCurrentDirectoryInExePath=1"
    call :find_console
    if defined CONSOLE pause
    goto :end_1
)

:: The lines that the launcher prints around the engine go to the error stream: the standard output is then that of
:: the engine alone, so a script can read it. The blank in front of ">&2" stays: cmd.exe reads a digit that stands
:: right in front of ">" as the number of a stream.
title AI-Phone-Debloater v%APP_VERSION%
echo ======================================================== >&2
echo   AI-Phone-Debloater v%APP_VERSION% (No Root - Safe Debloat) >&2
echo ======================================================== >&2
echo.>&2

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

:: Three moments need a person at the keyboard: the "pause" after the error above, the question before a Python
:: install, and the "pause" at the end, which keeps the window of a double click open. In front of each the launcher
:: finds out whether standard input is the console: find_console at the end of this file. A pipe, a file and NUL are
:: not: a question there waits without end for an answer, or gets none. No other start makes the check: it costs a
:: start of PowerShell.
set "CONSOLE="
if not defined PY call :find_console

:: If Python is not found, offer to install it via PowerShell. The launcher asks first, and only at the console.
:: Without a console it says how to go on and ends at once. No "pause" there: it would wait for a key.
:: At the console only a line that starts with y is a yes. The answer defaults to N, and set /p keeps that value
:: when it reads no text: at Enter alone, at the end of the input, and after Ctrl+C when the user then answers N
:: to the "Terminate batch job" question of cmd.exe. A batch file cannot tell these three apart, and it cannot
:: drop keys that were typed before the question showed. So none of them is a yes.
:: PSModulePath is cleared for the install: started from PowerShell 7, it names the modules of PowerShell 7, and
:: Windows PowerShell then cannot load the module that checks the signature of the installer. Without the variable
:: Windows PowerShell uses its own folders. The PATH is read with "!": cmd.exe puts in a value in percent signs
:: before it looks for the end of the ( ) block, and a PATH entry in quotes that holds a ")" would end the block.
if not defined PY (
    echo [INFO] Python 3.11 or newer was not found.
    if not defined CONSOLE (
        echo [ERROR] This launcher asks before it installs Python, and it found no console to ask at. Nothing was installed.
        echo [INFO] Install Python 3.11 or newer from https://www.python.org/downloads/ and start the tool again.
        echo [INFO] Or start this launcher in a Command Prompt or PowerShell window. There it asks before it installs Python.
        goto :end_1
    )
    echo [INFO] This launcher can download the Python 3.12.7 installer from python.org and run it.
    echo [INFO] The installer puts Python into your user profile and adds it to your PATH. Windows may ask for permission.
    set "INSTALL_PY=N"
    set /p "INSTALL_PY=Install Python 3.12.7 now? Enter alone means no. [y/N] "
    echo.
    if /i not "!INSTALL_PY:~0,1!"=="y" (
        echo [INFO] Python was not installed.
        echo [INFO] Install Python 3.11 or newer from https://www.python.org/downloads/ and start the tool again in a new terminal window.
        pause
        goto :end_1
    )
    set "PSModulePath="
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
    set "PATH=!PATH!;!LOCALAPPDATA!\Programs\Python\Python312;!LOCALAPPDATA!\Programs\Python\Python312\Scripts"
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
    goto :end_1
)
echo [OK] Python runtime: %PY% >&2

:: Lets the engine and the bridge download Android platform-tools into the tools folder beside bin\ when a
:: command needs adb and no adb is found. A value the user has set is kept: 0 forbids the download.
if not defined AI_PHONE_DEBLOATER_FETCH_ADB set "AI_PHONE_DEBLOATER_FETCH_ADB=1"

:: Launch debloat engine: all arguments pass straight through. None means the menu: at a console the engine opens
:: it by itself. Elsewhere it names the commands that need no terminal and ends with exit code 2, wrong usage.
:: The call stays outside ( ) blocks so an argument containing ")" cannot end one.
:: The engine starts in the folder the user called from, so a relative path in an argument (--packages-from,
:: --report-json, --export-ai) means the file there. NoDefaultCurrentDirectoryInExePath: cmd must not take a
:: "python" that lies in that folder when PY is a bare name.
echo Launching debloat engine... >&2
echo.>&2
set "ENGINE_ARGS=%*"
popd
set "NoDefaultCurrentDirectoryInExePath=1"
"%PY%" "%CLI_DIR%\src\debloat_engine.py" %*
set "RC=%ERRORLEVEL%"
echo.>&2
echo ======================================================== >&2
echo Debloat engine finished. >&2
echo ======================================================== >&2
:: After a start without arguments the window of a double click stays open until its last lines are read: "pause".
:: Only at the console: elsewhere "pause" can wait without end for a key.
if defined ENGINE_ARGS exit /b %RC%
if not defined CONSOLE call :find_console
if defined CONSOLE pause
exit /b %RC%

:: Sets CONSOLE when standard input is the console, and only then. When PowerShell cannot be started or fails,
:: CONSOLE stays unset: nothing is asked and nothing is installed. The install needs PowerShell too.
:: "type nul >CON" comes first: it fails when cmd.exe itself has no console, as after a detached start. PowerShell
:: gets a new console of its own there, and its answer could be about that one, not about the input of the launcher.
:: -InputFormat None: PowerShell itself must not read the input. Without it PowerShell can wait for the end of a pipe.
:find_console
set "CONSOLE="
(type nul >CON) 2>nul && powershell -NoProfile -InputFormat None -Command "exit [int]([Console]::IsInputRedirected -ne $false)" >nul 2>&1 && set "CONSOLE=1"
exit /b 0

:: The error ends of the ( ) blocks above jump here. From inside a block, "exit /b 1" sets the error level, but
:: cmd.exe can still end with exit code 0 when the block holds further commands and the launcher was started
:: without "call", as PowerShell and Python start it. Outside every block the exit code arrives.
:end_1
exit /b 1
