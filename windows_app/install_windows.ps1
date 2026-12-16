# ==============================================================================
# Zero-UAC User-Space Installer for `LifeAnalytics.exe` (`install_windows.ps1`)
# Installs into `%LOCALAPPDATA%\Programs\LifeAnalytics`, creates Start Menu `.lnk`,
# registers `HKCU\Software\Classes\lifeanalytics` custom URI protocol, enables
# user logon autostart, and launches the System Tray agent.
# ==============================================================================
[CmdletBinding()]
param(
    [string]$InstallDir = "",
    [switch]$UseScheduledTask,
    [switch]$NoAutostart,
    [switch]$NoLaunch
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    $InstallDir = Join-Path $env:LOCALAPPDATA "Programs\LifeAnalytics"
}

$CandidateExes = @(
    (Join-Path $ScriptDir "LifeAnalytics.exe"),
    (Join-Path $ScriptDir "dist\LifeAnalytics.exe")
)
$SourceExe = ""
foreach ($Cand in $CandidateExes) {
    if (Test-Path -LiteralPath $Cand) {
        $SourceExe = $Cand
        break
    }
}
if ([string]::IsNullOrWhiteSpace($SourceExe)) {
    throw "LifeAnalytics.exe not found next to install_windows.ps1 or in dist\. Run build_windows.ps1 first."
}

$CandidateIcons = @(
    (Join-Path $ScriptDir "AppIcon.ico"),
    (Join-Path $ScriptDir "build\AppIcon.ico")
)
$SourceIcon = ""
foreach ($IconCand in $CandidateIcons) {
    if (Test-Path -LiteralPath $IconCand) {
        $SourceIcon = $IconCand
        break
    }
}

Write-Host "[1/4] Installing LifeAnalytics into $InstallDir (Zero-UAC user space)..."
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

$TargetExe = Join-Path $InstallDir "LifeAnalytics.exe"
$TargetIcon = Join-Path $InstallDir "AppIcon.ico"

Copy-Item -LiteralPath $SourceExe -Destination $TargetExe -Force
if (-not [string]::IsNullOrWhiteSpace($SourceIcon)) {
    Copy-Item -LiteralPath $SourceIcon -Destination $TargetIcon -Force
}

Write-Host "[2/4] Creating Windows Start Menu shortcut..."
$StartMenuPrograms = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
New-Item -ItemType Directory -Force -Path $StartMenuPrograms | Out-Null
$ShortcutPath = Join-Path $StartMenuPrograms "LifeAnalytics.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $TargetExe
$Shortcut.WorkingDirectory = $InstallDir
$Shortcut.Description = "LifeAnalytics Real-Time Productivity & Hyper-Focus Agent"
if (Test-Path -LiteralPath $TargetIcon) {
    $Shortcut.IconLocation = "$TargetIcon,0"
} else {
    $Shortcut.IconLocation = "$TargetExe,0"
}
$Shortcut.Save()

Write-Host "[3/4] Registering HKCU lifeanalytics:// URI protocol and logon autostart..."
$ProtoProc = Start-Process -FilePath $TargetExe -ArgumentList @("--register-protocol") -Wait -PassThru -NoNewWindow
if ($ProtoProc.ExitCode -ne 0) {
    throw "Protocol registration failed with exit code $($ProtoProc.ExitCode)"
}

if (-not $NoAutostart) {
    $AutoProc = Start-Process -FilePath $TargetExe -ArgumentList @("--enable-autostart") -Wait -PassThru -NoNewWindow
    if ($AutoProc.ExitCode -ne 0) {
        throw "Autostart registration failed with exit code $($AutoProc.ExitCode)"
    }
}

if ($UseScheduledTask) {
    $TaskXmlPath = Join-Path $InstallDir "LifeAnalyticsTrayAgent.xml"
    $TaskProc = Start-Process -FilePath $TargetExe -ArgumentList @("--print-task-xml", "--out", $TaskXmlPath) -Wait -PassThru -NoNewWindow
    if ($TaskProc.ExitCode -ne 0) {
        throw "Scheduled task XML generation failed with exit code $($TaskProc.ExitCode)"
    }
    & schtasks.exe /Create /TN "LifeAnalyticsTrayAgent" /XML $TaskXmlPath /F | Out-Null
}

if (-not $NoLaunch) {
    Write-Host "[4/4] Launching LifeAnalytics System Tray Agent..."
    Start-Process -FilePath $TargetExe -WorkingDirectory $InstallDir
} else {
    Write-Host "[4/4] Skipping launch (-NoLaunch specified)."
}

Write-Host "LifeAnalytics Windows installation complete: $TargetExe"
