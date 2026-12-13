<#
.SYNOPSIS
    One-line installer for the PlumbCenter Windows desktop app.

.DESCRIPTION
    Downloads the PlumbCenter Windows build from GitHub Releases, checks its SHA-256
    against the .sha256 file published with it, installs it for the current user
    (no admin rights) to %LOCALAPPDATA%\Programs\PlumbCenter, and adds a Start Menu
    shortcut plus an "Apps & features" uninstall entry.

    Install:
        irm https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.ps1 | iex

    Uninstall:
        $env:PLUMBCENTER_UNINSTALL = "1"; irm https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.ps1 | iex
    or Settings > Apps > PlumbCenter > Uninstall, or from a saved copy:
        .\install.ps1 -Uninstall

    Settings (parameter, or environment variable when piped into iex):
        -Version     / PLUMBCENTER_VERSION       release to install (default: the latest release)
        -InstallDir  / PLUMBCENTER_INSTALL_DIR   default %LOCALAPPDATA%\Programs\PlumbCenter
        -ReleaseBase / PLUMBCENTER_RELEASE_BASE  URL or local folder holding the release assets
        -NoShortcut  / PLUMBCENTER_NO_SHORTCUT=1 skip the Start Menu shortcut
        -Uninstall   / PLUMBCENTER_UNINSTALL=1

    Python users can install the package instead: pipx install plumbcenter (or uv tool install plumbcenter).
#>
param(
    [string]$Version = $env:PLUMBCENTER_VERSION,
    [string]$InstallDir = $(if ($env:PLUMBCENTER_INSTALL_DIR) { $env:PLUMBCENTER_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA "Programs\PlumbCenter" }),
    [string]$ReleaseBase = $env:PLUMBCENTER_RELEASE_BASE,
    [switch]$NoShortcut = ($env:PLUMBCENTER_NO_SHORTCUT -eq "1"),
    [switch]$Uninstall = ($env:PLUMBCENTER_UNINSTALL -eq "1")
)

& {
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest is much faster without the progress bar

$Repo = "plumbnote/plumbcenter"
$StartMenuLink = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\PlumbCenter.lnk"
# Tests point this at a throwaway key; the real one is what Apps & features lists.
$UninstallKey = if ($env:PLUMBCENTER_UNINSTALL_KEY) { $env:PLUMBCENTER_UNINSTALL_KEY } else { "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PlumbCenter" }

function Write-Step([string]$Message) { Write-Host "==> $Message" -ForegroundColor Cyan }

function Stop-IfRunning([string]$Dir) {
    $exe = Join-Path $Dir "PlumbCenter.exe"
    $running = Get-Process -Name "PlumbCenter" -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and ($_.Path -ieq $exe) }
    if ($running) { throw "PlumbCenter is running from $Dir. Close it (also from the tray) and run the installer again." }
}

function Assert-SafeInstallDir([string]$Dir) {
    # Never delete a folder we didn't create: it must be missing, empty, or hold PlumbCenter.exe.
    if ((Test-Path $Dir) -and (Get-ChildItem -Force $Dir | Select-Object -First 1) -and
        -not (Test-Path (Join-Path $Dir "PlumbCenter.exe"))) {
        throw "$Dir already exists and is not a PlumbCenter install. Choose a new or empty folder, e.g. -InstallDir `"$(Join-Path $Dir 'PlumbCenter')`"."
    }
}

if ($Uninstall) {
    Write-Step "Uninstalling PlumbCenter from $InstallDir"
    Assert-SafeInstallDir $InstallDir
    Stop-IfRunning $InstallDir
    if (Test-Path $StartMenuLink) { Remove-Item -Force $StartMenuLink }
    if (Test-Path $UninstallKey) { Remove-Item -Recurse -Force $UninstallKey }
    if (Test-Path $InstallDir) { Remove-Item -Recurse -Force $InstallDir }
    Write-Host "PlumbCenter was removed. Your apps, provider keys and ~/.plumbnote settings were left in place." -ForegroundColor Green
    return
}

if (-not [Environment]::Is64BitOperatingSystem) {
    throw "PlumbCenter's Windows build needs 64-bit Windows. Install the Python package instead: pipx install plumbcenter"
}
if ($ReleaseBase -match '^http://') { throw "Refusing a plain http:// release base; use https:// or a local folder." }

# Windows PowerShell 5.1 may default to TLS 1.0, which GitHub rejects.
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch { }

if (-not $Version) {
    $latest = Invoke-RestMethod -UseBasicParsing -Uri "https://api.github.com/repos/$Repo/releases/latest" -Headers @{ "User-Agent" = "plumbcenter-install" }
    $Version = $latest.tag_name
}
$Version = $Version.TrimStart("v")
$Tag = "v$Version"
if (-not $ReleaseBase) { $ReleaseBase = "https://github.com/$Repo/releases/download/$Tag" }
$ZipName = "PlumbCenter-$Version-win64.zip"

function Save-WithProgress([string]$Uri, [string]$Destination) {
    # Invoke-WebRequest's own progress bar makes it many times slower, so print a line every 10%.
    $response = [Net.WebRequest]::Create($Uri).GetResponse()
    try {
        $total = $response.ContentLength
        $in = $response.GetResponseStream()
        $out = [IO.File]::Create($Destination)
        try {
            $buffer = New-Object byte[] 262144
            $done = 0; $next = 10
            while (($n = $in.Read($buffer, 0, $buffer.Length)) -gt 0) {
                $out.Write($buffer, 0, $n); $done += $n
                if ($total -gt 1MB -and ($done * 100 / $total) -ge $next) {   # not for the tiny .sha256 file
                    Write-Host ("    {0,3}%  {1:N1} of {2:N1} MB" -f $next, ($done / 1MB), ($total / 1MB))
                    $next += 10
                }
            }
        } finally { $out.Dispose(); $in.Dispose() }
    } finally { $response.Dispose() }
}

function Get-ReleaseFile([string]$Name, [string]$Destination) {
    if ($ReleaseBase -match '^https://') {
        Save-WithProgress "$ReleaseBase/$Name" $Destination
    } else {
        $source = Join-Path $ReleaseBase $Name
        if (-not (Test-Path $source)) { throw "Release file not found: $source" }
        Copy-Item -Force $source $Destination
    }
}

$Work = Join-Path ([IO.Path]::GetTempPath()) ("plumbcenter-install-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force $Work | Out-Null

try {
    Write-Step "Downloading PlumbCenter $Version"
    $zipPath = Join-Path $Work $ZipName
    Get-ReleaseFile $ZipName $zipPath
    Get-ReleaseFile "$ZipName.sha256" "$zipPath.sha256"

    Write-Step "Checking SHA-256"
    $expected = ([regex]::Match((Get-Content -Raw "$zipPath.sha256"), '\b[0-9a-fA-F]{64}\b')).Value.ToLowerInvariant()
    if (-not $expected) { throw "$ZipName.sha256 holds no SHA-256. Nothing was installed." }
    # .NET, not Get-FileHash: that cmdlet is missing when powershell.exe inherits PowerShell 7's module path.
    $stream = [IO.File]::OpenRead($zipPath)
    try { $sha = [Security.Cryptography.SHA256]::Create(); $actual = (-join ($sha.ComputeHash($stream) | ForEach-Object { $_.ToString("x2") })) }
    finally { $stream.Dispose() }
    if ($actual -ne $expected) {
        throw "Checksum mismatch for $ZipName (expected $expected, got $actual). Nothing was installed."
    }
    Write-Host "    $ZipName $actual  OK"

    Write-Step "Unpacking"
    $unpacked = Join-Path $Work "unpacked"
    Add-Type -AssemblyName System.IO.Compression.FileSystem   # .NET, for the same reason as the hash
    [IO.Compression.ZipFile]::ExtractToDirectory($zipPath, $unpacked)
    # The build zips the PlumbCenter folder itself; accept a flat zip too.
    $staging = if (Test-Path (Join-Path $unpacked "PlumbCenter\PlumbCenter.exe")) { Join-Path $unpacked "PlumbCenter" } else { $unpacked }
    if (-not (Test-Path (Join-Path $staging "PlumbCenter.exe"))) { throw "The download does not contain PlumbCenter.exe. Nothing was installed." }

    Write-Step "Installing to $InstallDir"
    Assert-SafeInstallDir $InstallDir
    Stop-IfRunning $InstallDir
    # Copy next to the target first (works across drives), then swap by renaming,
    # so a failure at any point leaves the previous install untouched.
    New-Item -ItemType Directory -Force (Split-Path $InstallDir -Parent) | Out-Null
    $newDir = "$InstallDir.new"; $oldDir = "$InstallDir.old"
    foreach ($d in @($newDir, $oldDir)) { if (Test-Path $d) { Remove-Item -Recurse -Force $d } }
    Copy-Item -Recurse $staging $newDir
    if (Test-Path $InstallDir) { Rename-Item $InstallDir (Split-Path $oldDir -Leaf) }
    try {
        Rename-Item $newDir (Split-Path $InstallDir -Leaf)
    } catch {
        if (Test-Path $oldDir) { Rename-Item $oldDir (Split-Path $InstallDir -Leaf) }
        throw
    }
    if (Test-Path $oldDir) { Remove-Item -Recurse -Force $oldDir }
    $exe = Join-Path $InstallDir "PlumbCenter.exe"

    if (-not $NoShortcut) {
        New-Item -ItemType Directory -Force (Split-Path $StartMenuLink -Parent) | Out-Null
        $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($StartMenuLink)
        $shortcut.TargetPath = $exe
        # Not $InstallDir: a process working inside that folder keeps it in use, so the next update
        # could not rename it.
        $shortcut.WorkingDirectory = $env:USERPROFILE
        $shortcut.IconLocation = "$exe,0"
        $shortcut.Description = "PlumbCenter - install, launch and update the Plumbnote apps"
        $shortcut.Save()
    }

    # The uninstall entry runs a saved copy of this script. When piped into iex there is no
    # file, so use the copy published with the release, checked like the app.
    $selfCopy = Join-Path $InstallDir "uninstall.ps1"
    if ($PSCommandPath) {
        Copy-Item -Force $PSCommandPath $selfCopy
    } else {
        Get-ReleaseFile "install.ps1" $selfCopy
    }
    New-Item -Force $UninstallKey | Out-Null
    $size = [int]((Get-ChildItem -Recurse -File $InstallDir | Measure-Object Length -Sum).Sum / 1KB)
    $values = @{
        DisplayName     = "PlumbCenter"
        DisplayVersion  = $Version
        Publisher       = "Plumbnote"
        DisplayIcon     = "$exe,0"
        InstallLocation = $InstallDir
        URLInfoAbout    = "https://github.com/$Repo"
        UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$selfCopy`" -Uninstall -InstallDir `"$InstallDir`""
    }
    foreach ($k in $values.Keys) { Set-ItemProperty -Path $UninstallKey -Name $k -Value $values[$k] }
    Set-ItemProperty -Path $UninstallKey -Name EstimatedSize -Value $size -Type DWord
    Set-ItemProperty -Path $UninstallKey -Name NoModify -Value 1 -Type DWord
    Set-ItemProperty -Path $UninstallKey -Name NoRepair -Value 1 -Type DWord

    Write-Host ""
    Write-Host "PlumbCenter $Version is installed." -ForegroundColor Green
    if (-not $NoShortcut) { Write-Host "Open it from the Start Menu (PlumbCenter), or run:" } else { Write-Host "Run it with:" }
    Write-Host "    & `"$exe`""
}
finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Work
}
}
