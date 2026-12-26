<#
Builds the release package in dist\ (GitHub Actions runs this for every version tag; it runs locally too):

    dist\Starfall-<version>-win-x64.zip     the app, with the native face and the browser helper already built
    dist\Starfall-<version>-Setup.exe       the same as a Windows installer (with -Installer: needs Inno Setup 6.3+)
    dist\SHA256SUMS.txt                     checksums that install.ps1 checks

    powershell -ExecutionPolicy Bypass -File tools\package.ps1 [-Installer]

Needs git (for the file list), Rust (the face) and the .NET Framework 4 compiler that ships with Windows.
Downloaded parts (Python, the engine, the speech models) are not in the package: setup.ps1 fetches them on
the user's PC, each from its own publisher and checksum-verified.
#>
param([switch]$Installer)
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
$Version = (Get-Content (Join-Path $Root 'VERSION') | Select-Object -First 1).Trim()
$Dist = Join-Path $Root 'dist'
$Name = "Starfall-$Version-win-x64"
$Stage = Join-Path $Dist $Name

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

Step "Building the native face and the browser helper ($Version)"
$cargo = (Get-Command cargo -ErrorAction SilentlyContinue).Source
if (-not $cargo) { $cargo = Join-Path $env:USERPROFILE '.cargo\bin\cargo.exe' }
if (-not (Test-Path $cargo)) { throw 'Rust (cargo) is needed to build the native face.' }
Push-Location (Join-Path $Root 'face')
$previous = $ErrorActionPreference; $ErrorActionPreference = 'Continue'   # cargo reports progress on stderr
& $cargo build --release --quiet 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
Pop-Location
if ($code) { throw 'The native face did not build.' }
& (Join-Path $Root 'desktop\BuildBrowserControls.ps1')
if ($LASTEXITCODE) { throw 'The browser helper did not build.' }

Step 'Collecting the files'
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
$files = & git -C $Root ls-files --cached --others --exclude-standard
if ($LASTEXITCODE) { throw 'git is needed to list the files.' }
# Not shipped: the README's pictures and videos (GitHub shows them) and the bench/test pages.
$skip = '^(docs/assets/|\.github/|dist/)'
$files = @($files | Where-Object { $_ -notmatch $skip } | Sort-Object -Unique)
foreach ($file in $files) {
    $from = Join-Path $Root $file
    if (-not (Test-Path $from -PathType Leaf)) { continue }   # deleted but not yet committed
    $to = Join-Path $Stage $file
    New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null
    Copy-Item $from $to
}
Copy-Item (Join-Path $Root 'face\target\release\starfall-face.exe') (Join-Path $Stage 'desktop\starfall-face.exe')
Copy-Item (Join-Path $Root 'desktop\Starfall.BrowserControls.exe') (Join-Path $Stage 'desktop\Starfall.BrowserControls.exe')
# Batch files must keep Windows line endings, whatever the checkout did.
Get-ChildItem $Stage -Recurse -Include *.cmd, *.bat | ForEach-Object {
    $text = [IO.File]::ReadAllText($_.FullName) -replace "`r?`n", "`r`n"
    [IO.File]::WriteAllText($_.FullName, $text)
}
Write-Host "   $((Get-ChildItem $Stage -Recurse -File).Count) files"

Step "Writing $Name.zip"
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$zip = Join-Path $Dist "$Name.zip"
if (Test-Path $zip) { Remove-Item $zip }
$archive = [IO.Compression.ZipFile]::Open($zip, 'Create')
try {
    foreach ($item in Get-ChildItem $Stage -Recurse -File) {
        $entry = $item.FullName.Substring($Stage.Length + 1).Replace('\', '/')   # forward slashes: any unzip tool
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $item.FullName, $entry, 'Optimal')
    }
} finally { $archive.Dispose() }
Write-Host "   $([math]::Round((Get-Item $zip).Length / 1MB, 1)) MB"

if ($Installer) {
    Step "Writing Starfall-$Version-Setup.exe (Inno Setup)"
    $iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
    if (-not $iscc) {
        $iscc = @("${env:ProgramFiles(x86)}", $env:ProgramFiles, "$env:LOCALAPPDATA\Programs") | ForEach-Object {
            Get-ChildItem $_ -Filter 'Inno Setup *' -Directory -ErrorAction SilentlyContinue } |
            Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'ISCC.exe' } |
            Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if (-not $iscc) { throw 'Inno Setup 6.3 or later (ISCC.exe) is needed for the installer.' }
    & $iscc /Q "/DAppVersion=$Version" "/DSourceDir=$Stage" "/DOutputDir=$Dist" (Join-Path $Root 'installer\Starfall.iss')
    if ($LASTEXITCODE) { throw 'The installer did not build.' }
}

Step 'Checksums'
$sums = Get-ChildItem $Dist -File | Where-Object { $_.Name -match "^Starfall-$([regex]::Escape($Version))-.+\.(zip|exe)$" } | ForEach-Object {
    "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)"
}
# Unix line endings, so that sha256sum -c (Git Bash, Linux) reads it as well as install.ps1 does.
[IO.File]::WriteAllText((Join-Path $Dist 'SHA256SUMS.txt'), (($sums -join "`n") + "`n"))
$sums | ForEach-Object { Write-Host "   $_" }
Remove-Item $Stage -Recurse -Force
