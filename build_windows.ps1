# Build a Windows executable and installer for IntPad.
# Run from this folder:  powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
# The GitHub build runs it in two steps so the app can be signed in between:
#   -Step App   then   -Step Installer

param([ValidateSet("All", "App", "Installer")][string]$Step = "All")

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Signing happens only when a certificate is configured (see sign.ps1).
$signing = [bool]($env:INTPAD_CERT_SHA1 -or $env:INTPAD_PFX)
if (-not $signing) {
    Write-Host "Unsigned build: no certificate set (see SIGNING.md)" -ForegroundColor Yellow
}

if ($Step -ne "Installer") {
    Write-Host "Installing build tools..." -ForegroundColor Cyan
    python -m pip install --upgrade pyinstaller pillow

    Write-Host "Generating icons..." -ForegroundColor Cyan
    python make_icon.py

    # A folder build without UPX: antivirus tools flag self-extracting one-file
    # exes far more often. The installer packs the folder into one setup.exe.
    Write-Host "Building IntPad.exe..." -ForegroundColor Cyan
    python -m PyInstaller --noconfirm --clean --onedir --windowed --noupx `
        --name "IntPad" `
        --distpath "build\windows" `
        --workpath "build\windows\work" `
        --specpath "build\windows" `
        --icon "$PSScriptRoot\assets\icon.ico" `
        --version-file "$PSScriptRoot\version_info.txt" `
        --add-data "$PSScriptRoot\assets\icon.png;assets" `
        smart_notepad.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
    if ($signing) {
        Write-Host "Signing the app..." -ForegroundColor Cyan
        $unsigned = @(Get-ChildItem "build\windows\IntPad" -Recurse -Include *.exe, *.dll, *.pyd |
            Where-Object { (Get-AuthenticodeSignature $_.FullName).Status -ne "Valid" } |
            ForEach-Object { $_.FullName })
        if ($unsigned) { & "$PSScriptRoot\sign.ps1" @unsigned }
    }

    Write-Host "Done: build\windows\IntPad\IntPad.exe" -ForegroundColor Green
}
if ($Step -eq "App") { exit 0 }

# Optional: build the installer if Inno Setup 6 is installed.
function Find-Iscc {
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    )
    foreach ($path in $candidates) {
        if ($path -and (Test-Path $path)) { return $path }
    }
    return $null
}

$iscc = Find-Iscc
if ($iscc) {
    Write-Host "Building installer with Inno Setup..." -ForegroundColor Cyan
    $isccArgs = @("installer_windows.iss")
    if ($signing) {
        # Inno Setup calls sign.ps1 for both the installer and the uninstaller.
        $isccArgs += "/DSign"
        $isccArgs += '/Sintpad=powershell.exe -NoProfile -ExecutionPolicy Bypass -File $q' +
            "$PSScriptRoot\sign.ps1" + '$q $f'
    }
    & $iscc @isccArgs
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE" }
    if ($signing) {
        $status = (Get-AuthenticodeSignature "dist\IntPad-Setup.exe").Status
        if ($status -ne "Valid") {
            throw "Windows does not trust the signature ($status). The website was not updated."
        }
    }
    Write-Host "Done: dist\IntPad-Setup.exe" -ForegroundColor Green

    # Publish to the website and keep the size on the page current.
    New-Item -ItemType Directory -Force "site\downloads" | Out-Null
    Copy-Item "dist\IntPad-Setup.exe" "site\downloads\IntPad-Setup.exe" -Force
    $setup = Get-Item "site\downloads\IntPad-Setup.exe"
    $size = "{0}M" -f [math]::Round($setup.Length / 1MB)
    $page = "$PSScriptRoot\site\index.html"
    $html = [IO.File]::ReadAllText($page)
    $line = '${1}file:"downloads/IntPad-Setup.exe",size:" ' + $size + '"}'
    $html = $html -replace '(win:\s*\{[^\r\n]*?)file:"[^"]*",size:"[^"]*"\}', $line
    [IO.File]::WriteAllText($page, $html)
    Write-Host "Updated site\index.html ($size)" -ForegroundColor Green
} else {
    Write-Host "Inno Setup not found. Install it from https://jrsoftware.org/isinfo.php to build IntPad-Setup.exe" -ForegroundColor Yellow
}
