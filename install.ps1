<#
Starfall in one command (PowerShell, not as administrator):

    irm https://raw.githubusercontent.com/starsailor2/STARFALL/main/install.ps1 | iex

Installs the latest release into %USERPROFILE%\Starfall: downloads the package from GitHub Releases, checks its
SHA-256, runs setup.ps1 there (Python, the Freefall engine and the speech models, about 1 GB), then adds a Start
Menu shortcut and the `starfall` command. Run it again, or `starfall update`, to update: your settings, voiceprint
and downloaded parts stay.

Before running it, optionally:
    $env:STARFALL_DIR = 'D:\Starfall'     another folder
    $env:STARFALL_VERSION = '0.1.0'       a given release ('main' = the newest source, built on this PC)
    $env:STARFALL_CODEX = '1'             also use a ChatGPT plan through the Codex CLI
    $env:STARFALL_PACKAGE = 'C:\path\Starfall-0.1.0-win-x64.zip'   install a package already downloaded
In a git clone, it runs `git pull` instead of downloading a package.
#>
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$Repo = 'starsailor2/STARFALL'
$Dir = if ($env:STARFALL_DIR) { $env:STARFALL_DIR } else { Join-Path $env:USERPROFILE 'Starfall' }
$Want = if ($env:STARFALL_VERSION) { $env:STARFALL_VERSION.TrimStart('v') } else { 'latest' }

function Say($text, $color = 'Gray') { Write-Host "  $text" -ForegroundColor $color }

Write-Host "`n  Starfall -> $Dir`n" -ForegroundColor Cyan
if (-not [Environment]::Is64BitOperatingSystem -or [Environment]::OSVersion.Version.Major -lt 10) {
    throw 'Starfall needs 64-bit Windows 10 or 11.'
}

# A running Starfall holds its files open: stop it first (only its own programs).
$cli = Join-Path $Dir 'tools\starfall.ps1'
if (Test-Path $cli) { & powershell -NoProfile -ExecutionPolicy Bypass -File $cli stop | Out-Null }

$work = Join-Path $env:TEMP "starfall-install-$PID"
New-Item -ItemType Directory -Force $work | Out-Null
try {
    if (Test-Path (Join-Path $Dir '.git')) {
        Say 'This folder is a git clone: updating it with git pull.'
        & git -C $Dir pull --ff-only
        if ($LASTEXITCODE) { throw 'git pull failed; resolve it in the clone, then run this again.' }
    } else {
        $source = $null
        if ($env:STARFALL_PACKAGE) {
            # A package already on this PC (offline installs, testing a build): checked against the
            # SHA256SUMS.txt beside it when there is one.
            $zip = (Resolve-Path $env:STARFALL_PACKAGE).Path
            $sumsFile = Join-Path (Split-Path $zip) 'SHA256SUMS.txt'
            if (Test-Path $sumsFile) {
                $line = Get-Content $sumsFile | Where-Object { $_ -match [regex]::Escape((Split-Path $zip -Leaf)) } | Select-Object -First 1
                $actual = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
                if (-not $line -or ($line -split '\s+')[0].ToLower() -ne $actual) { throw "The package checksum does not match ($actual)." }
                Say 'Checksum verified.' 'Green'
            }
            $source = Join-Path $work 'package'
            Expand-Archive $zip $source
        } elseif ($Want -ne 'main') {
            $api = if ($Want -eq 'latest') { "https://api.github.com/repos/$Repo/releases/latest" }
                   else { "https://api.github.com/repos/$Repo/releases/tags/v$Want" }
            try { $release = Invoke-RestMethod $api -UseBasicParsing -TimeoutSec 30 }
            catch {
                if ($Want -ne 'latest') { throw "Release v$Want was not found on GitHub." }
                $release = $null
                Say 'No release published yet: installing the newest source instead.' 'Yellow'
            }
            if ($release) {
                $asset = $release.assets | Where-Object { $_.name -like 'Starfall-*-win-x64.zip' } | Select-Object -First 1
                $sums = $release.assets | Where-Object { $_.name -eq 'SHA256SUMS.txt' } | Select-Object -First 1
                if (-not $asset -or -not $sums) { throw "Release $($release.tag_name) has no Windows package." }
                Say "Downloading Starfall $($release.tag_name.TrimStart('v')) ($([math]::Round($asset.size / 1MB, 1)) MB)"
                $zip = Join-Path $work $asset.name
                Invoke-WebRequest $asset.browser_download_url -OutFile $zip -UseBasicParsing
                Invoke-WebRequest $sums.browser_download_url -OutFile (Join-Path $work 'SHA256SUMS.txt') -UseBasicParsing
                $line = Get-Content (Join-Path $work 'SHA256SUMS.txt') | Where-Object { $_ -match [regex]::Escape($asset.name) } | Select-Object -First 1
                $expected = if ($line) { ($line -split '\s+')[0].ToLower() } else { '' }
                $actual = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
                if (-not $expected -or $expected -ne $actual) { throw "The package checksum does not match ($actual); nothing was changed." }
                Say 'Checksum verified.' 'Green'
                $source = Join-Path $work 'package'
                Expand-Archive $zip $source
            }
        }
        if (-not $source) {
            $zip = Join-Path $work 'main.zip'
            Invoke-WebRequest "https://github.com/$Repo/archive/refs/heads/main.zip" -OutFile $zip -UseBasicParsing
            Expand-Archive $zip (Join-Path $work 'src')
            $source = Join-Path $work 'src\STARFALL-main'
        }
        New-Item -ItemType Directory -Force $Dir | Out-Null
        # Over an older copy: state\ (your settings and voiceprint) and the downloaded parts stay as they are.
        Copy-Item (Join-Path $source '*') $Dir -Recurse -Force
    }
} finally {
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}

$setup = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $Dir 'setup.ps1'))
if ($env:STARFALL_CODEX -eq '1') { $setup += '-Codex' }
& powershell @setup
if ($LASTEXITCODE) { throw 'setup.ps1 stopped: read the message above, fix it and run this again.' }

if ($env:STARFALL_NO_SHORTCUTS -ne '1') {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Dir 'tools\starfall.ps1') register | Out-Null
    $bin = Join-Path $Dir 'bin'
    if (($env:Path -split ';') -notcontains $bin) { $env:Path = "$env:Path;$bin" }   # this window too
}
Write-Host ''
Say 'Starfall is ready.' 'Green'
Say 'Start it:  starfall   (or Starfall in the Start Menu, or Starfall.cmd in the folder)'
Say 'Then click the star at the bottom right (or press Ctrl+Space) and talk.'
Say 'Models and API keys: right-click the star > Settings.   Check everything: starfall doctor'
Write-Host ''
