# "irm ... | iex" runs this text in the user's own session, not as a script file. The block keeps
# $ErrorActionPreference and every variable below, the session token among them, out of that session.
& {
$ErrorActionPreference = 'Stop'

$RepoUrl   = "https://github.com/Rovoxia/AI-Phone-Debloater/archive/refs/heads/main.zip"
$Subfolder = "cli"
$InstallDir  = "$HOME\.ai-phone-debloater"
$BridgePort  = "53123"
$AppUrl      = "https://debloater.rovoxia.com/app?bridge=1"

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "  AI-Phone-Debloater WebApp Local ADB Bridge (Windows)" -ForegroundColor Green
Write-Host "========================================================" -ForegroundColor Cyan

# While a bridge of an earlier run holds the port, a new one cannot start, and the page opened below
# would carry a token that the running bridge refuses. Asked before the sync, which replaces the files that
# the running bridge uses. Only this bridge answers /health with "adb_available".
$BridgeRunning = $false
try {
    $Health = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 -Uri "http://127.0.0.1:$BridgePort/health"
    $BridgeRunning = $Health.Content -match '"adb_available"'
}
catch { }
if ($BridgeRunning) {
    Write-Host "[ERROR] A bridge is already running on this computer. Open the URL that it printed in its terminal window, or stop it there with Ctrl+C and run this command again." -ForegroundColor Red
    return
}

# --- Version sync (as in run.ps1, without its start of the installed copy when the download fails) ---
$TempDir  = Join-Path $env:TEMP ([Guid]::NewGuid().ToString())
$ZipFile  = Join-Path $TempDir "repo.zip"

try {
    New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
    Write-Host "[INFO] Fetching latest repository files..." -ForegroundColor Yellow
    Invoke-WebRequest -Uri $RepoUrl -OutFile $ZipFile

    Write-Host "[INFO] Extracting archive..." -ForegroundColor Yellow
    Expand-Archive -Path $ZipFile -DestinationPath $TempDir -Force

    $ExtractedRoot = Get-ChildItem -Path $TempDir -Directory | Select-Object -First 1
    $SourceSubfolder = Join-Path $ExtractedRoot.FullName $Subfolder

    if (-not (Test-Path $SourceSubfolder)) {
        throw "Subfolder '$Subfolder' not found in the repository archive."
    }

    $InstalledVersionFile = Join-Path $InstallDir "VERSION"
    $InstalledVersion = ""
    if (Test-Path $InstalledVersionFile) {
        $InstalledVersion = "$(Get-Content $InstalledVersionFile -Raw)".Trim()
    }

    $NewVersionFile = Join-Path $ExtractedRoot.FullName "VERSION"
    $NewVersion = ""
    if (Test-Path $NewVersionFile) {
        $NewVersion = (Get-Content $NewVersionFile -Raw).Trim()
    } else {
        throw "VERSION file not found in repository archive."
    }

    $VersionChanged = ($InstalledVersion -ne $NewVersion) -or (-not (Test-Path $InstallDir))

    Write-Host "[INFO] Syncing CLI to $InstallDir (Version: $NewVersion)..." -ForegroundColor Yellow

    # First the mark of a complete copy goes: a sync that is stopped from here on leaves no folder that run.ps1
    # takes for a complete copy when it starts without a network.
    Remove-Item -Force $InstalledVersionFile -ErrorAction SilentlyContinue

    if ($VersionChanged) {
        if ($InstalledVersion -ne "") {
            Write-Host "[INFO] Version update detected ($InstalledVersion -> $NewVersion). Refreshing binaries and ADB tools..." -ForegroundColor Yellow
        }
        $ToolsDir = Join-Path $InstallDir "tools"
        if (Test-Path $ToolsDir) {
            Remove-Item -Recurse -Force $ToolsDir -ErrorAction SilentlyContinue
        }
    }

    # Clean existing install directory except tools (tools only purged if version changed) and
    # backups: an older version saved its snapshots there, and the engine still restores from them
    if (Test-Path $InstallDir) {
        Get-ChildItem -Path $InstallDir | Where-Object { $_.Name -notin "tools", "backups" } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    } else {
        New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
    }

    # Copy updated CLI files
    Copy-Item -Recurse -Force "$SourceSubfolder\*" $InstallDir

    # Copy VERSION file
    if (Test-Path $NewVersionFile) {
        Copy-Item -Force $NewVersionFile $InstallDir
    }

    # Not left to the finally block: it never runs when the window is closed while the bridge is open.
    Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue

    Write-Host "[SUCCESS] Ready!" -ForegroundColor Green

    # Python first: when it is missing, the launcher asks in this window before it installs one. No page is open
    # by then: its window would cover the question, and its token would be for a bridge that never starts.
    # The output is not captured or redirected: the question is part of it.
    # "cmd.exe /c call", with the path in quotes of its own: for a batch file that is started directly, cmd.exe
    # does not always report the exit code that the file set with "exit /b".
    $Launcher = Join-Path $InstallDir "bin\debloat.bat"
    # What the launcher writes to the error stream is no error of this script. Where PowerShell reads that stream
    # itself, as in the ISE, the first such line would end the script under 'Stop'.
    $ErrorActionPreference = 'Continue'
    & cmd.exe /c call "`"$Launcher`"" --version
    $ErrorActionPreference = 'Stop'
    if ($LASTEXITCODE -ne 0) {
        throw "The launcher ended with exit code $LASTEXITCODE. Its messages above say why. The bridge was not started."
    }

    # Per-session token: the bridge refuses device calls without it. It reaches the web app
    # in the URL fragment, which a browser never sends to any server.
    $TokenBytes = New-Object byte[] 16
    $Rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $Rng.GetBytes($TokenBytes) } finally { $Rng.Dispose() }
    $Token = [BitConverter]::ToString($TokenBytes).Replace('-', '').ToLower()

    Write-Host "[INFO] Opening WebApp workspace in default browser..." -ForegroundColor Green
    Start-Process "$AppUrl#token=$Token"

    Write-Host "[INFO] Starting bridge server on http://127.0.0.1:$BridgePort" -ForegroundColor DarkGray

    Write-Host "[INFO] Press Ctrl+C in this terminal to stop the bridge when done." -ForegroundColor DarkGray
    # Set only now, so the browser started above does not inherit it.
    $env:AIPD_BRIDGE_TOKEN = $Token
    # As above for the version: the launcher and the bridge write to the error stream too.
    $ErrorActionPreference = 'Continue'
    & (Join-Path $InstallDir "bin\debloat.bat") --bridge --port $BridgePort
}
catch {
    Write-Host "[ERROR] $_" -ForegroundColor Red
    # Not "exit": run through iex it ends the user's session, and the window closes before the error is read.
    throw
}
finally {
    $env:AIPD_BRIDGE_TOKEN = $null
    if (Test-Path $TempDir) {
        Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue
    }
}
}
