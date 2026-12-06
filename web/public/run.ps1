# "irm ... | iex" runs this text in the user's own session, not as a script file. The block keeps
# $ErrorActionPreference and every variable below out of that session.
& {
$ErrorActionPreference = 'Stop'

$RepoUrl   = "https://github.com/Rovoxia/AI-Phone-Debloater/archive/refs/heads/main.zip"
$Subfolder = "cli"
$InstallDir  = "$HOME\.ai-phone-debloater"

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "  AI-Phone-Debloater Zero-Git Runner (Windows)" -ForegroundColor Green
Write-Host "========================================================" -ForegroundColor Cyan

$TempDir  = Join-Path $env:TEMP ([Guid]::NewGuid().ToString())
$ZipFile  = Join-Path $TempDir "repo.zip"

New-Item -ItemType Directory -Force -Path $TempDir | Out-Null

try {
    Write-Host "[INFO] Fetching latest repository files..." -ForegroundColor Yellow
    Invoke-WebRequest -Uri $RepoUrl -OutFile $ZipFile

    Write-Host "[INFO] Extracting archive..." -ForegroundColor Yellow
    Expand-Archive -Path $ZipFile -DestinationPath $TempDir -Force

    $ExtractedRoot = Get-ChildItem -Path $TempDir -Directory | Select-Object -First 1
    $SourceSubfolder = Join-Path $ExtractedRoot.FullName $Subfolder

    if (-not (Test-Path $SourceSubfolder)) {
        throw "Subfolder '$Subfolder' not found in the repository archive."
    }

    # Version comparison
    $InstalledVersionFile = Join-Path $InstallDir "VERSION"
    $InstalledVersion = ""
    if (Test-Path $InstalledVersionFile) {
        $InstalledVersion = (Get-Content $InstalledVersionFile -Raw).Trim()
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

    # If the version changed, remove the old tools folder. The engine downloads the platform-tools again when it needs adb and finds none.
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

    # Not left to the finally block: it never runs when the window is closed while the tool is open.
    Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue

    Write-Host "[SUCCESS] Ready!" -ForegroundColor Green

    $Launcher = Join-Path $InstallDir "bin\debloat.bat"
    if (-not (Test-Path $Launcher)) {
        $Launcher = Join-Path $InstallDir "debloat.bat"
    }

    if (Test-Path $Launcher) {
        Write-Host "[INFO] Launching debloater interactive engine..." -ForegroundColor Green
        & $Launcher
    } else {
        Write-Host "[ERROR] Launcher script not found at bin\debloat.bat or root." -ForegroundColor Red
    }
}
catch {
    Write-Host "[ERROR] $_" -ForegroundColor Red
    # Not "exit": run through iex it ends the user's session, and the window closes before the error is read.
    throw
}
finally {
    if (Test-Path $TempDir) {
        Write-Host "[INFO] Cleaning up temporary files..." -ForegroundColor DarkGray
        Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue
    }
}
}
