# Builds the Windows release of the companion:
#   release\dist\DeskHub-<version>-portable.zip   unzip anywhere, run deskhub.exe
#   release\dist\DeskHub-<version>-setup.exe      per-user installer (needs Inno Setup 6)
#
#   powershell -ExecutionPolicy Bypass -File companion\release\build.ps1 [-SkipInstaller]
param([switch]$SkipInstaller)

$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$companion = Split-Path $here -Parent
$repo = Split-Path $companion -Parent
$build = Join-Path $here "build"
$dist = Join-Path $here "dist"
$app = Join-Path $build "dist\DeskHub"

$version = (Select-String -Path (Join-Path $companion "pyproject.toml") -Pattern '^version\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Write-Host "Desk Hub $version"
New-Item -ItemType Directory -Force $build, $dist | Out-Null

# Icon (the tray icon, drawn large) and the exe version resource.
Push-Location $companion
try {
    uv sync --quiet
    if ($LASTEXITCODE) { throw "uv sync failed" }
    $env:DH_ICO = Join-Path $build "deskhub.ico"
    uv run python -c "import io, os; from PIL import Image; from deskhub.tray import icon_png, AMBER; Image.open(io.BytesIO(icon_png(AMBER, 256))).save(os.environ['DH_ICO'], sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"
    if ($LASTEXITCODE) { throw "icon failed" }
} finally { Pop-Location }

$parts = @(($version -split '[.+-]')[0..2] | ForEach-Object { [int]("0$_" -replace '\D', '') })
while ($parts.Count -lt 3) { $parts += 0 }
$tuple = "$($parts[0]), $($parts[1]), $($parts[2]), 0"
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($tuple), prodvers=($tuple)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('ProductName', 'Desk Hub'),
    StringStruct('FileDescription', 'Desk Hub companion'),
    StringStruct('FileVersion', '$version'),
    StringStruct('ProductVersion', '$version'),
    StringStruct('LegalCopyright', 'MIT License')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
"@ | Set-Content -Encoding utf8 (Join-Path $build "version.txt")

# The app folder.
Push-Location $companion
try {
    uv run --with "pyinstaller>=6.10" pyinstaller (Join-Path $here "deskhub.spec") --noconfirm --clean `
        --distpath (Join-Path $build "dist") --workpath (Join-Path $build "work")
    if ($LASTEXITCODE) { throw "PyInstaller failed" }
} finally { Pop-Location }

# Portable: the same folder plus a `portable` marker, so config.toml stays next to the exe.
$stage = Join-Path $build "portable\DeskHub"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force (Split-Path $stage) | Out-Null
Copy-Item -Recurse $app $stage
"Keeps config.toml in this folder. Delete this file to use %APPDATA%\DeskHub instead." |
    Set-Content -Encoding utf8 (Join-Path $stage "portable")
$zip = Join-Path $dist "DeskHub-$version-portable.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
Compress-Archive -Path $stage -DestinationPath $zip -CompressionLevel Optimal
Write-Host "Portable:  $zip"

if ($SkipInstaller) { return }
$iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) {
    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $iscc) {
    Write-Warning "Inno Setup 6 not found, so no installer. Install it (winget install JRSoftware.InnoSetup) and run this again."
    return
}
& $iscc /Q "/DAppVersion=$version" "/DSourceDir=$app" "/DOutputDir=$dist" `
    "/DIconFile=$(Join-Path $build 'deskhub.ico')" "/DLicenseFile=$(Join-Path $repo 'LICENSE')" (Join-Path $here "deskhub.iss")
if ($LASTEXITCODE) { throw "Inno Setup failed" }
Write-Host "Installer: $(Join-Path $dist "DeskHub-$version-setup.exe")"
