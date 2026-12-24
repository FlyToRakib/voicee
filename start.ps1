<#
Installs what is missing, then starts Voicee and opens it in your browser.

  .\start.ps1             Use the NVIDIA GPU if there is one, otherwise the CPU
  .\start.ps1 -Cpu        Always use the CPU, with a much smaller download
  .\start.ps1 -NoBrowser  Do not open the browser
  .\start.ps1 -Yes        Do not ask before installing uv
  .\start.ps1 -SetupOnly  Install, but do not start
#>
param([switch]$Cpu, [switch]$NoBrowser, [switch]$Yes, [switch]$SetupOnly)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

function Write-Step($text) { Write-Host "`n  $text" -ForegroundColor Cyan }
function Stop-Setup($text) { Write-Host "`n  $text`n" -ForegroundColor Red; exit 1 }

function Find-Uv {
    $found = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue
    if ($found) { return @($found)[0].Source }
    $places = @("$env:USERPROFILE\.local\bin\uv.exe", "$env:LOCALAPPDATA\Microsoft\WinGet\Links\uv.exe")
    $places += @(Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv_*\uv.exe" -ErrorAction SilentlyContinue |
        ForEach-Object { $_.FullName })
    return $places | Where-Object { Test-Path $_ } | Select-Object -First 1
}

$uv = Find-Uv
if (-not $uv) {
    Write-Host "`n  Voicee needs uv, a small free tool that installs Python packages (https://docs.astral.sh/uv)."
    if (-not $Yes) {
        $answer = Read-Host "  Install it now? [Y/n]"
        if ($answer -and $answer -notmatch '^(y|yes)$') { Stop-Setup 'Setup stopped. Install uv yourself, then run this again.' }
    }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    $uv = Find-Uv
    if (-not $uv) { Stop-Setup 'uv could not be installed. See https://docs.astral.sh/uv, then run this again.' }
}

$variant = 'cpu'
if (-not $Cpu -and (Get-Command nvidia-smi -CommandType Application -ErrorAction SilentlyContinue)) { $variant = 'cuda' }

# Installs a locked Python environment. Skipped when nothing has changed since last time.
function Install-Python($folder, $label, $options) {
    $stamp = Join-Path $folder '.venv\.voicee'
    $want = (Get-FileHash (Join-Path $folder 'uv.lock')).Hash + " $options"
    if ((Test-Path $stamp) -and ((Get-Content $stamp -Raw).Trim() -eq $want)) { return }
    Write-Step $label
    & $uv sync --project $folder --python 3.12 --locked @options
    if ($LASTEXITCODE) { Stop-Setup 'The installation did not finish. Check your internet connection and disk space, then run this again.' }
    Set-Content $stamp $want -Encoding ascii
}

Install-Python "$root\server" 'Installing the Voicee server' @('--no-dev', '--inexact')
$size = if ($variant -eq 'cuda') { 'with GPU support. This downloads about 3 GB, once' } else { 'for the CPU. This downloads about 500 MB, once' }
Install-Python "$root\engines\kokoro" "Installing the Kokoro engine $size" @('--extra', $variant)

# Builds the web app when it is missing or its source is newer.
$index = "$root\web\dist\index.html"
$files = @(Get-ChildItem "$root\web\src", "$root\web\public" -Recurse -File)
$files += Get-Item "$root\web\index.html", "$root\web\pnpm-lock.yaml"
$source = $files | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not (Test-Path $index) -or (Get-Item $index).LastWriteTime -lt $source.LastWriteTime) {
    Write-Step 'Building the web app'
    Push-Location "$root\web"
    $env:CI = 'true'
    $node = Get-Command node -CommandType Application -ErrorAction SilentlyContinue
    $major = if ($node) { [int]((& node --version) -replace '^v(\d+).*', '$1') } else { 0 }
    # Without a recent Node.js, a private copy is used and nothing is added to the system.
    $run = @(if ($major -ge 22) { @('npx.cmd') } else { @($uv, 'tool', 'run', '--from', 'nodejs-wheel==22.*', 'npx') })
    $rest = @($run | Select-Object -Skip 1)
    & $run[0] @rest --yes pnpm@11.28.5 install --frozen-lockfile
    if (-not $LASTEXITCODE) { & $run[0] @rest --yes pnpm@11.28.5 run build }
    $failed = $LASTEXITCODE
    Pop-Location
    if ($failed) { Stop-Setup 'The web app could not be built. The messages above say why.' }
}

if ($SetupOnly) { Write-Step 'Voicee is installed.'; exit 0 }
$env:PYTHONUTF8 = '1'
$options = @(if ($NoBrowser) { @() } else { @('--open') })
& "$root\server\.venv\Scripts\python.exe" -m voicee @options
exit $LASTEXITCODE
