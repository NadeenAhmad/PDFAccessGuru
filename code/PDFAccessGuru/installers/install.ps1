# PDFAccessGuru installer for Windows.
#
# Copy only this one line (not this file), paste it into Command Prompt or PowerShell and press Enter:
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.ps1 | iex"
#
# What it does (nothing needs admin rights):
#   1. installs uv, a small program that installs Python tools (only if it is missing),
#   2. installs PDFAccessGuru with its own Python (you do not need Python yourself),
#   3. adds PDFAccessGuru to the Start menu and the desktop,
#   4. checks that PDFAccessGuru starts, and says which version is installed.
# It stops at the first step that does not work and says so. Run it again at any time to update.
# PDFACCESSGURU_SOURCE can point to another package source (e.g. a local wheel file) for testing.
#
# PowerShell does not stop by itself when a program (uv, pdfaccessguru) fails, even with
# ErrorActionPreference Stop, so every step checks $LASTEXITCODE. Keep this file ASCII only.
$ErrorActionPreference = "Stop"
$source = if ($env:PDFACCESSGURU_SOURCE) { $env:PDFACCESSGURU_SOURCE } else { "pdfaccessguru" }
$installLine = 'powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.ps1 | iex"'

function Stop-Install([string]$problem, [string]$advice) {
    Write-Host ""
    Write-Host $problem -ForegroundColor Red
    if ($advice) { Write-Host $advice }
    Write-Host "To try again, copy this one line, paste it here and press Enter:"
    Write-Host "  $installLine"
    Write-Host "If it still does not work, please report it with a screenshot of this window:"
    Write-Host "  https://github.com/NadeenAhmad/PDFAccessGuru/issues"
    exit 1
}

# An administrator window (or a window of another account) installs PDFAccessGuru for that account,
# not for the person who is signed in to Windows. Say so clearly, but do not stop.
$account = $env:USERNAME
$elevated = $false
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $account = $identity.Name
    $elevated = ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
} catch { }
$signedIn = ""
try { $signedIn = [string](Get-CimInstance Win32_ComputerSystem -ErrorAction Stop).UserName } catch { }
$otherAccount = $signedIn -and (($signedIn -split '\\')[-1] -ne ($account -split '\\')[-1])
$adminNote = ""
if ($elevated -or $otherAccount) {
    $how = if ($elevated) { "as administrator" } else { "as another account" }
    $adminNote = "Please note: this window runs $how, as the account `"$account`". PDFAccessGuru is installed for this account only."
    if ($otherAccount) { $adminNote += " The account signed in to Windows is `"$signedIn`"." }
    $adminNote += " If PDFAccessGuru is for another account, close this window, open Command Prompt or PowerShell normally (not with `"Run as administrator`"), and paste the line again."
    Write-Host ""
    Write-Host $adminNote -ForegroundColor Yellow
    Write-Host ""
}

Write-Host "Installing PDFAccessGuru ..."

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) {
    $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
    if (-not (Test-Path $uv)) {
        Write-Host "Step 1 of 4: installing uv (a small helper that installs Python tools) ..."
        $global:LASTEXITCODE = 1
        try { powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex" } catch { }
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $uv)) {
            Stop-Install "PDFAccessGuru was NOT installed: step 1 did not work (uv could not be installed)." "Please check your internet connection."
        }
    }
}

Write-Host "Step 2 of 4: installing PDFAccessGuru (this can take a few minutes the first time) ..."
# --no-build: only use ready-made packages, so no compiler is needed on any computer.
$global:LASTEXITCODE = 1
try { & $uv tool install --upgrade --no-build --python 3.13 $source } catch { }
if ($LASTEXITCODE -ne 0) {
    Stop-Install "PDFAccessGuru was NOT installed: step 2 did not work (see the messages above)." "Please check your internet connection. If PDFAccessGuru is open, close it first (button `"Close the app`")."
}
try { & $uv tool update-shell | Out-Null } catch { }   # new windows find "pdfaccessguru"; not needed below

$global:LASTEXITCODE = 1
$toolBin = ""
try { $toolBin = [string](& $uv tool dir --bin) } catch { }
$toolBin = $toolBin.Trim()
$exe = if ($toolBin) { Join-Path $toolBin "pdfaccessguru.exe" } else { "" }
$app = if ($toolBin) { Join-Path $toolBin "pdfaccessguru-app.exe" } else { "" }
if ($LASTEXITCODE -ne 0 -or -not $exe -or -not (Test-Path $exe)) {
    Stop-Install "PDFAccessGuru was NOT installed: the program was not found after step 2." ""
}

# The exact line that opens the app, for this window: Command Prompt and PowerShell need different
# quotes when the path has a space (for example in the user name).
$openLine = $app
if ($app -match '\s') {
    $parent = ""
    try {
        $parentId = (Get-CimInstance Win32_Process -Filter "ProcessId=$PID" -ErrorAction Stop).ParentProcessId
        $parent = (Get-Process -Id $parentId -ErrorAction Stop).ProcessName
    } catch { }
    $openLine = if ($parent -eq "cmd") { "`"$app`"" } else { "& `"$app`"" }
}

Write-Host "Step 3 of 4: adding PDFAccessGuru to the Start menu and the desktop ..."
$global:LASTEXITCODE = 1
try { & $exe shortcut } catch { }
if ($LASTEXITCODE -ne 0) {
    Stop-Install "PDFAccessGuru could not be added to the Start menu and the desktop (step 3). You can still open it with this line:`n  $openLine" ""
}

Write-Host "Step 4 of 4: checking that PDFAccessGuru starts ..."
$global:LASTEXITCODE = 1
$version = ""
try { $version = [string](& $exe --version) } catch { }
$version = $version.Trim()
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^PDFAccessGuru \d') {
    Stop-Install "PDFAccessGuru was installed, but it does not start (step 4)." ""
}

Write-Host ""
Write-Host "Done. $version is installed." -ForegroundColor Green
Write-Host "Open PDFAccessGuru with the icon on your desktop or from the Start menu."
Write-Host "If the Start menu does not find it yet (Windows can take a few minutes), paste this line here and press Enter:"
Write-Host "  $openLine"
Write-Host "On the first start it downloads two free helper programs and some fonts (about 77 MB, once)."
if ($adminNote) {
    Write-Host ""
    Write-Host $adminNote -ForegroundColor Yellow
}
