<#
Starfall in one command (PowerShell):

    irm https://raw.githubusercontent.com/starsailor2/STARFALL/main/install.ps1 | iex

Gets Starfall into %USERPROFILE%\Starfall (with git if you have it, else as a zip) and runs setup.ps1 there.
Another folder: set $env:STARFALL_DIR first. A ChatGPT plan through the Codex CLI: set $env:STARFALL_CODEX = '1'.
The native face (installs Rust for your user): set $env:STARFALL_RUST = '1'.
Run it again to update; finished setup parts are skipped. Nothing is installed system-wide.
#>
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Repo = 'https://github.com/starsailor2/STARFALL'
$Dir = if ($env:STARFALL_DIR) { $env:STARFALL_DIR } else { Join-Path $env:USERPROFILE 'Starfall' }

Write-Host "`n  Starfall -> $Dir`n" -ForegroundColor Cyan
if (Get-Command git -ErrorAction SilentlyContinue) {
    if (Test-Path (Join-Path $Dir '.git')) { git -C $Dir pull --ff-only }
    else { git clone --depth 1 "$Repo.git" $Dir }
    if ($LASTEXITCODE) { throw 'git could not get Starfall.' }
} else {
    $zip = Join-Path $env:TEMP 'starfall-main.zip'
    $unpacked = Join-Path $env:TEMP 'starfall-main'
    Invoke-WebRequest "$Repo/archive/refs/heads/main.zip" -OutFile $zip -UseBasicParsing
    if (Test-Path $unpacked) { Remove-Item $unpacked -Recurse -Force }
    Expand-Archive $zip $unpacked
    New-Item -ItemType Directory -Force $Dir | Out-Null
    # Copy over an older copy; state/ (your settings and voiceprint) and downloaded parts stay as they are.
    Copy-Item (Join-Path $unpacked 'STARFALL-main\*') $Dir -Recurse -Force
    Remove-Item $zip, $unpacked -Recurse -Force
}

$setup = @('-ExecutionPolicy', 'Bypass', '-File', (Join-Path $Dir 'setup.ps1'))
if ($env:STARFALL_CODEX -eq '1') { $setup += '-Codex' }
if ($env:STARFALL_RUST -eq '1') { $setup += '-Rust' }
& powershell @setup
if ($LASTEXITCODE) { throw 'setup.ps1 stopped; read the message above, fix it and run this again.' }
Write-Host "`n  Start Starfall: $Dir\Starfall.cmd`n" -ForegroundColor Green
