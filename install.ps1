# PlumbCenter one-line installer for Windows PowerShell.
#
#   irm https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.ps1 | iex
#
# Installs with pipx when available, then uv, then a private venv under
# %LOCALAPPDATA%\PlumbCenter. No admin rights, no downloaded binary execution.
# Overrides: -Ref, -Source, -InstallDir, -BinDir, -NoPathUpdate, -DryRun.
[CmdletBinding()]
param(
    [string]$Ref = $env:PLUMBCENTER_REF,
    [string]$Source = $env:PLUMBCENTER_SOURCE,
    [string]$InstallDir = $env:PLUMBCENTER_INSTALL_DIR,
    [string]$BinDir = $env:PLUMBCENTER_BIN_DIR,
    [switch]$NoPathUpdate,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
if ($env:PLUMBCENTER_INSTALL_DRY_RUN -eq '1') { $DryRun = $true }
$Repo = if ($env:PLUMBCENTER_REPO) { $env:PLUMBCENTER_REPO } else { 'plumbnote/plumbcenter' }
if (-not $Ref) { $Ref = 'v1.2.0' }   # the release; -Ref main for the development branch
$AssetUrl = if ($env:PLUMBCENTER_ARCHIVE_URL) {
    $env:PLUMBCENTER_ARCHIVE_URL
} else {
    "https://github.com/$Repo/archive/$Ref.tar.gz"
}

function Invoke-InstallStep {
    param([string]$FilePath, [string[]]$Arguments)
    if ($DryRun) {
        Write-Host "dry-run: $FilePath $($Arguments -join ' ')"
        return
    }
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$FilePath exited with code $LASTEXITCODE"
    }
}

if ($Source) {
    $Spec = $Source
    Write-Host "Source: $Spec"
} else {
    $Spec = "plumbcenter @ $AssetUrl"
    Write-Host "Source: $AssetUrl"
}

$pipx = Get-Command pipx -ErrorAction SilentlyContinue
if ($pipx) {
    Write-Host 'Installing PlumbCenter with pipx...'
    Invoke-InstallStep -FilePath $pipx.Source -Arguments @('install', '--force', $Spec)
    Write-Host 'Done. First run: plumbcenter status'
    return
}

$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($uv) {
    Write-Host 'Installing PlumbCenter with uv tool...'
    Invoke-InstallStep -FilePath $uv.Source -Arguments @('tool', 'install', '--force', $Spec)
    Write-Host 'Done. First run: plumbcenter status'
    return
}

$Python = $env:PLUMBCENTER_PYTHON
if (-not $Python) {
    foreach ($candidate in @('python', 'python3', 'py')) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($cmd) {
            & $cmd.Source -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
            if ($LASTEXITCODE -eq 0) {
                $Python = $cmd.Source
                break
            }
        }
    }
}
if (-not $Python) {
    throw 'Python 3.11 or newer is required (https://www.python.org/downloads/)'
}

$Base = if ($InstallDir) { $InstallDir } else { Join-Path $env:LOCALAPPDATA 'PlumbCenter' }
$Venv = Join-Path $Base 'venv'
$Bin = if ($BinDir) { $BinDir } else { Join-Path $Base 'bin' }
$VenvPython = Join-Path $Venv 'Scripts\python.exe'

Write-Host "Installing PlumbCenter into $Venv ..."
Invoke-InstallStep -FilePath $Python -Arguments @('-m', 'venv', $Venv)
Invoke-InstallStep -FilePath $VenvPython -Arguments @('-m', 'pip', 'install', '--disable-pip-version-check', '--upgrade', $Spec)

if ($DryRun) {
    Write-Host "dry-run: write $Bin\plumbcenter.cmd and $Bin\plumbcenter-gui.cmd"
} else {
    New-Item -ItemType Directory -Force -Path $Bin | Out-Null
    Set-Content -Path (Join-Path $Bin 'plumbcenter.cmd') -Encoding ASCII -Value @(
        '@echo off',
        "`"$VenvPython`" -m plumbcenter %*"
    )
    Set-Content -Path (Join-Path $Bin 'plumbcenter-gui.cmd') -Encoding ASCII -Value @(
        '@echo off',
        "`"$VenvPython`" -m plumbcenter.gui %*"
    )
}

$onPath = ($env:Path -split ';') -contains $Bin
if (-not $onPath -and -not $NoPathUpdate -and -not $DryRun) {
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if ($userPath -notlike "*$Bin*") {
        $newPath = if ($userPath) { "$userPath;$Bin" } else { $Bin }
        [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
        Write-Host "Added $Bin to your user PATH. Open a new terminal to use it."
    }
}

Write-Host 'Done. First run: plumbcenter status'
