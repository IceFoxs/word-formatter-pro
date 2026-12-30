# Build Windows onedir executable + portable zip + Inno Setup installer (x64).
$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Root

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "==> Creating virtual environment"
    python -m venv .venv
    $VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
}

Write-Host "==> Installing dependencies"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -e ".[dev,win]"

$Version = & $VenvPython -c "import sys; sys.path.insert(0, 'src'); from wfp.version import __version__; print(__version__)"

Write-Host "==> Generating icons/assets"
& $VenvPython tools\make_icons.py
if ($LASTEXITCODE -ne 0) { throw "icon generation failed" }

Write-Host "==> Writing build info"
$Commit = ""
if (Get-Command git -ErrorAction SilentlyContinue) {
    $Commit = (& git -C $Root rev-parse --short HEAD 2>$null | Select-Object -First 1)
    if ($Commit) { $Commit = "$Commit".Trim() }
}
if (-not $Commit -and $env:GITHUB_SHA) { $Commit = $env:GITHUB_SHA.Substring(0, 7) }
$BuildDate = Get-Date -Format "yyyy-MM-dd"
$BuildInfoPath = Join-Path $Root "src\wfp\ui\assets\build_info.json"
Set-Content -Path $BuildInfoPath -Encoding UTF8 -Value (@{ commit = $Commit; date = $BuildDate } | ConvertTo-Json -Compress)

Write-Host "==> Building GUI application (onedir)"
& $VenvPython -m PyInstaller --noconfirm --clean packaging\pyinstaller\wfp_gui.spec
if ($LASTEXITCODE -ne 0) { throw "GUI build failed" }

Write-Host "==> Building CLI executable"
& $VenvPython -m PyInstaller --noconfirm --clean packaging\pyinstaller\wfp_cli.spec
if ($LASTEXITCODE -ne 0) { throw "CLI build failed" }

Write-Host "==> Creating portable zip"
$PortableDir = Join-Path $Root "dist\WordFormatterPro"
Copy-Item (Join-Path $Root "dist\wfp-cli.exe") (Join-Path $PortableDir "wfp-cli.exe") -Force
$PortableZip = Join-Path $Root "dist\WordFormatterPro-$Version-win64-portable.zip"
if (Test-Path $PortableZip) { Remove-Item $PortableZip -Force }
Compress-Archive -Path (Join-Path $PortableDir "*") -DestinationPath $PortableZip -Force

Write-Host "==> Building installer with Inno Setup"
$Iscc = $null
$Candidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)
foreach ($candidate in $Candidates) {
    if ($candidate -and (Test-Path $candidate)) { $Iscc = $candidate; break }
}
if ($Iscc) {
    & $Iscc (Join-Path $Root "packaging\windows\installer.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed" }
    Write-Host "Installer created in dist\"
} else {
    Write-Warning "Inno Setup 6 not found. Install it from https://jrsoftware.org/isdl.php and re-run, or use dist\WordFormatterPro-$Version-win64-portable.zip"
}

Write-Host "==> Done"
Get-ChildItem (Join-Path $Root "dist") | Select-Object Name, Length
