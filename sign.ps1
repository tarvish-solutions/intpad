# Signs the files given as arguments. build_windows.ps1 and Inno Setup call this.
#
# Set one of:
#   INTPAD_CERT_SHA1   thumbprint of a certificate in your Windows certificate store
#                    (USB token, or a cloud signing app such as eSigner CKA)
#   INTPAD_PFX and INTPAD_PFX_PASSWORD   a .pfx file
# Optional: INTPAD_TIMESTAMP_URL (your certificate seller's timestamp server)

param([Parameter(Mandatory, ValueFromRemainingArguments)][string[]]$Files)

$ErrorActionPreference = "Stop"

$signtool = (Get-Command signtool -ErrorAction SilentlyContinue).Source
if (-not $signtool) {
    $signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\signtool.exe" -ErrorAction SilentlyContinue |
        Sort-Object { [version]$_.Directory.Parent.Name } |
        Select-Object -Last 1 -ExpandProperty FullName
}
if (-not $signtool) { throw "signtool.exe not found. Install the Windows SDK signing tools." }

if ($env:INTPAD_CERT_SHA1) {
    $cert = @("/sha1", ($env:INTPAD_CERT_SHA1 -replace '[^0-9A-Fa-f]', ''))
} elseif ($env:INTPAD_PFX) {
    $cert = @("/f", $env:INTPAD_PFX, "/p", $env:INTPAD_PFX_PASSWORD)
} else {
    throw "No certificate set. Set INTPAD_CERT_SHA1, or INTPAD_PFX and INTPAD_PFX_PASSWORD."
}

$timestamp = "http://timestamp.digicert.com"
if ($env:INTPAD_TIMESTAMP_URL) { $timestamp = $env:INTPAD_TIMESTAMP_URL }

& $signtool sign @cert /fd SHA256 /tr $timestamp /td SHA256 /d "IntPad" $Files
if ($LASTEXITCODE -ne 0) { throw "signtool failed with exit code $LASTEXITCODE" }
