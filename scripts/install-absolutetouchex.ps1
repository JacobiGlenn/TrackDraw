# Download AbsoluteTouchEx (atloader.exe + atdll.dll) into AbsoluteTouchEx/
# Run from project root: powershell -ExecutionPolicy Bypass -File scripts/install-absolutetouchex.ps1

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent (Split-Path -Parent $PSCommandPath)
$targetDir = Join-Path $projectRoot "AbsoluteTouchEx"
$zipUrl = "https://github.com/apsun/AbsoluteTouchEx/releases/download/1.1.0/AbsoluteTouch-1.1.0.zip"
$zipPath = Join-Path $env:TEMP "AbsoluteTouch-1.1.0.zip"
$extractDir = Join-Path $env:TEMP "AbsoluteTouchExtract"

if (-not (Test-Path $targetDir)) {
    New-Item -ItemType Directory -Path $targetDir | Out-Null
}

Write-Host "Downloading AbsoluteTouchEx 1.1.0..."
Invoke-WebRequest -Uri $zipUrl -OutFile $zipPath -UseBasicParsing

Write-Host "Extracting..."
if (Test-Path $extractDir) { Remove-Item $extractDir -Recurse -Force }
Expand-Archive -Path $zipPath -DestinationPath $extractDir -Force

# Zip may contain atloader.exe / atdll.dll in root or in a versioned subfolder
$found = Get-ChildItem -Path $extractDir -Recurse -Include "atloader.exe","atdll.dll" -ErrorAction SilentlyContinue
if (-not $found) {
    Write-Host "Expected atloader.exe and atdll.dll in the zip. Listing contents:"
    Get-ChildItem -Path $extractDir -Recurse | ForEach-Object { $_.FullName }
    exit 1
}

$loader = $found | Where-Object { $_.Name -eq "atloader.exe" } | Select-Object -First 1
$dll = $found | Where-Object { $_.Name -eq "atdll.dll" } | Select-Object -First 1
if ($loader) { Copy-Item $loader.FullName -Destination (Join-Path $targetDir "atloader.exe") -Force; Write-Host "Installed atloader.exe" }
if ($dll) { Copy-Item $dll.FullName -Destination (Join-Path $targetDir "atdll.dll") -Force; Write-Host "Installed atdll.dll" }

Remove-Item $zipPath -Force -ErrorAction SilentlyContinue
Remove-Item $extractDir -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "Done. Run 'Run with AbsoluteTouchEx.bat' or: AbsoluteTouchEx\atloader.exe python main.py"
Write-Host "In the app: Shift+F6 = enable absolute touch, Shift+F7 = calibrate."
