# ==============================================================================
# Clean-Room Native Windows 10/11 `LifeAnalytics.exe` Builder (`build_windows.ps1`)
# Generates multi-size `AppIcon.ico`, compiles standalone `--noconsole` GUI `.exe`
# via PyInstaller, smoke-tests Contract C CLI modes, and packages
# `LifeAnalytics-Windows.zip` + `.sha256`.
# ==============================================================================
[CmdletBinding()]
param(
    [string]$PythonExe = "python",
    [switch]$SkipSmokeTests
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$BuildDir = Join-Path $ScriptDir "build"
$PyInstallerWorkDir = Join-Path $BuildDir "pyinstaller_work"
$PyInstallerSpecDir = Join-Path $BuildDir "pyinstaller_spec"
$DistDir = Join-Path $ScriptDir "dist"
$StagingDir = Join-Path $BuildDir "LifeAnalytics-Windows"
$IconPath = Join-Path $BuildDir "AppIcon.ico"
$EntryScript = Join-Path $ScriptDir "__main__.py"

New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null
New-Item -ItemType Directory -Force -Path $PyInstallerWorkDir | Out-Null
New-Item -ItemType Directory -Force -Path $PyInstallerSpecDir | Out-Null
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

Write-Host "[1/5] Generating multi-size Windows AppIcon.ico (16..256px)..."
& $PythonExe (Join-Path $ScriptDir "generate_icon.py")
if ($LASTEXITCODE -ne 0) {
    throw "generate_icon.py failed with exit code $LASTEXITCODE"
}
if (-not (Test-Path -LiteralPath $IconPath)) {
    throw "AppIcon.ico was not created at $IconPath"
}

$IconBytes = [System.IO.File]::ReadAllBytes($IconPath)
if ($IconBytes.Length -lt 6 -or $IconBytes[0] -ne 0 -or $IconBytes[1] -ne 0 -or $IconBytes[2] -ne 1 -or $IconBytes[3] -ne 0) {
    throw "AppIcon.ico has an invalid Windows ICO header"
}

Write-Host "[2/5] Compiling standalone Windows tray executable LifeAnalytics.exe via PyInstaller..."
$PyInstallerArgs = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--onefile",
    "--noconsole",
    "--name", "LifeAnalytics",
    "--icon", $IconPath,
    "--distpath", $DistDir,
    "--workpath", $PyInstallerWorkDir,
    "--specpath", $PyInstallerSpecDir,
    "--paths", $RepoRoot,
    "--add-data", "$IconPath;.",
    "--collect-submodules", "windows_app",
    "--collect-submodules", "desktop_agent",
    $EntryScript
)
& $PythonExe @PyInstallerArgs
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$BuiltExe = Join-Path $DistDir "LifeAnalytics.exe"
if (-not (Test-Path -LiteralPath $BuiltExe)) {
    throw "Expected compiled executable not found at $BuiltExe"
}

if (-not $SkipSmokeTests) {
    Write-Host "[3/5] Running Contract C native executable smoke probes..."
    $HeadlessProbeFile = Join-Path $BuildDir "headless_probe.json"
    $ShieldProbeFile = Join-Path $BuildDir "shield_probe.json"
    Remove-Item -LiteralPath $HeadlessProbeFile, $ShieldProbeFile -Force -ErrorAction SilentlyContinue

    $HeadProc = Start-Process -FilePath $BuiltExe -ArgumentList @("--headless-once", "--out", $HeadlessProbeFile) -Wait -PassThru -NoNewWindow
    if ($HeadProc.ExitCode -ne 0) {
        throw "LifeAnalytics.exe --headless-once failed with exit code $($HeadProc.ExitCode)"
    }
    if (-not (Test-Path -LiteralPath $HeadlessProbeFile)) {
        throw "Headless probe JSON output was not written to $HeadlessProbeFile"
    }
    $HeadlessJson = Get-Content -LiteralPath $HeadlessProbeFile -Raw -Encoding UTF8
    $ParsedHeadless = $HeadlessJson | ConvertFrom-Json
    if ($ParsedHeadless.source -ne "windows_native_app" -or $ParsedHeadless.supported_browsers_count -ne 24) {
        throw "Unexpected --headless-once payload: $HeadlessJson"
    }

    $ShieldProc = Start-Process -FilePath $BuiltExe -ArgumentList @("--verify-shield-self-test", "--out", $ShieldProbeFile) -Wait -PassThru -NoNewWindow
    if ($ShieldProc.ExitCode -ne 0) {
        throw "LifeAnalytics.exe --verify-shield-self-test failed with exit code $($ShieldProc.ExitCode)"
    }
    if (-not (Test-Path -LiteralPath $ShieldProbeFile)) {
        throw "Shield self-test JSON output was not written to $ShieldProbeFile"
    }
    $ShieldJson = Get-Content -LiteralPath $ShieldProbeFile -Raw -Encoding UTF8
    $ParsedShield = $ShieldJson | ConvertFrom-Json
    if ($ParsedShield.status -ne "ok" -or $ParsedShield.window_width -ne 560 -or $ParsedShield.window_height -ne 390) {
        throw "Unexpected --verify-shield-self-test payload: $ShieldJson"
    }
    Remove-Item -LiteralPath $HeadlessProbeFile, $ShieldProbeFile -Force -ErrorAction SilentlyContinue
}

Write-Host "[4/5] Assembling LifeAnalytics-Windows distribution bundle..."
if (Test-Path -LiteralPath $StagingDir) {
    Remove-Item -LiteralPath $StagingDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $StagingDir | Out-Null

Copy-Item -LiteralPath $BuiltExe -Destination (Join-Path $StagingDir "LifeAnalytics.exe") -Force
Copy-Item -LiteralPath $IconPath -Destination (Join-Path $StagingDir "AppIcon.ico") -Force
Copy-Item -LiteralPath (Join-Path $ScriptDir "install_windows.ps1") -Destination (Join-Path $StagingDir "install_windows.ps1") -Force

$ZipPath = Join-Path $DistDir "LifeAnalytics-Windows.zip"
if (Test-Path -LiteralPath $ZipPath) {
    Remove-Item -LiteralPath $ZipPath -Force
}
Compress-Archive -Path (Join-Path $StagingDir "*") -DestinationPath $ZipPath -Force

Write-Host "[5/5] Writing SHA-256 integrity manifest..."
$HashObj = Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256
$ShaFile = "$ZipPath.sha256"
$HashLine = "$($HashObj.Hash.ToLowerInvariant())  LifeAnalytics-Windows.zip"
[System.IO.File]::WriteAllText($ShaFile, "$HashLine`n", [System.Text.Encoding]::UTF8)

Write-Host "Built native Windows executable: $BuiltExe"
Write-Host "Packaged Windows archive: $ZipPath"
Write-Host "SHA-256: $HashLine"
