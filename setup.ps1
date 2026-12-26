<#
Starfall setup: everything that is not in the repository, downloaded or built on this PC.
Safe to run again; finished parts are skipped.

    powershell -ExecutionPolicy Bypass -File setup.ps1                  the app (about 1 GB)
    powershell -ExecutionPolicy Bypass -File setup.ps1 -Codex           also use a ChatGPT plan through the Codex CLI
    powershell -ExecutionPolicy Bypass -File setup.ps1 -BenchModels     also the models the hearing benches compare
    powershell -ExecutionPolicy Bypass -File setup.ps1 -Rust            also install Rust (per user) for the native face

The native face (face/, Rust) draws the star at 60 fps; it is built when Rust is installed, otherwise Starfall
draws its star with Python as before.

A release package (GitHub Releases) already holds the native face and the browser helper, so Rust is not needed.
If neither uv nor Python 3.12 is installed, setup fetches uv (checksum-verified) and Python 3.12 into runtime\.

Nothing is installed system-wide: no services, no PATH or registry changes. It all lives in this folder.
(The installers add a Start Menu shortcut and the `starfall` command; `starfall uninstall` removes them.)
#>
param([switch]$Codex, [switch]$BenchModels, [switch]$SkipModels, [switch]$Rust)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is far faster without its progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$Root = $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Engine = Join-Path $Root 'runtime\PFiles64\Freefall\brain\python\python.exe'
$Models = Join-Path $Root 'hearing\models'
$FreefallMsi = 'https://github.com/walidboulanouar/freefall/releases/download/v0.3.0/Freefall-windows-x64.msi'
$FreefallSha256 = '3d8e58fe9de50db96f83176f8855cac56ed002b3a0c885660820832f03c96da9'
$Asr = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models'
$UvZip = 'https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip'
$UvSha256 = '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f'
$Speaker = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models'

# A log of every run, for when setup runs in a window that closes (the installer) or a report is needed.
try { Start-Transcript -Path (Join-Path $env:TEMP 'starfall-setup.log') -Force | Out-Null } catch { }
Write-Host "Starfall setup in $Root (PowerShell $($PSVersionTable.PSVersion), $([IntPtr]::Size * 8)-bit)"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Done($text) { Write-Host "   $text" -ForegroundColor Green }
function Download($url, $out) {
    if (Test-Path $out) { return }
    Write-Host "   downloading $(Split-Path $url -Leaf)"
    for ($try = 1; ; $try++) {
        try { Invoke-WebRequest -Uri $url -OutFile "$out.part" -UseBasicParsing; break }
        catch {
            if ($try -ge 3) { throw "Could not download $url ($($_.Exception.Message)). Check the connection and run setup again." }
            Write-Host "   retrying ($($_.Exception.Message))" -ForegroundColor Yellow
            Start-Sleep -Seconds (3 * $try)
        }
    }
    Move-Item "$out.part" $out -Force
}
function Model($name) {
    if (Test-Path (Join-Path $Models $name)) { Done "$name already here"; return }
    $archive = Join-Path $Models "$name.tar.bz2"
    Download "$Asr/$name.tar.bz2" $archive
    & tar -xjf $archive -C $Models
    if ($LASTEXITCODE) { throw "Could not unpack $name" }
    Remove-Item $archive
    Done $name
}

if (-not [Environment]::Is64BitOperatingSystem -or [Environment]::OSVersion.Version.Major -lt 10) {
    throw 'Starfall needs 64-bit Windows 10 or 11.'
}

Step 'Python environment (.venv, Python 3.12 with Tk)'
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
$localUv = Join-Path $Root 'runtime\uv\uv.exe'
if (-not $uv -and (Test-Path $localUv)) { $uv = $localUv }
$py312 = $false
if (-not $uv -and (Get-Command py -ErrorAction SilentlyContinue)) {
    # Asked through cmd: in Windows PowerShell a native program's error text would stop this script.
    & cmd /c 'py -3.12 -c "import tkinter" >nul 2>nul'; $py312 = -not $LASTEXITCODE
}
if (-not $uv -and -not $py312) {
    # Neither uv nor Python 3.12: fetch uv (one file, checksum-verified) and let it bring Python 3.12.
    New-Item -ItemType Directory -Force (Split-Path $localUv) | Out-Null
    $zip = Join-Path $env:TEMP 'starfall-uv.zip'
    Download $UvZip $zip
    $hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
    if ($hash -ne $UvSha256) { Remove-Item $zip; throw "uv package checksum mismatch ($hash)" }
    Expand-Archive $zip (Split-Path $localUv) -Force
    Remove-Item $zip
    $uv = $localUv
}
if ($uv -eq $localUv) {
    # Our own uv keeps its Python inside this folder too.
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $Root 'runtime\python'
}
if (-not (Test-Path $Python)) {
    if ($uv) { & $uv venv (Join-Path $Root '.venv') --python 3.12 }
    else { & py -3.12 -m venv (Join-Path $Root '.venv') }
    if ($LASTEXITCODE) { throw 'Could not create the Python environment.' }
}
if ($uv) { & $uv pip install -q --python $Python -r (Join-Path $Root 'requirements.txt') }
else { & $Python -m pip install -q -r (Join-Path $Root 'requirements.txt') }
& $Python -c "import tkinter, sherpa_onnx, sounddevice, soundfile, numpy, PIL"
if ($LASTEXITCODE) { throw 'The Python environment is incomplete (tkinter and the requirements must import).' }
Done 'ready'

Step 'Freefall engine runtime (MIT, its own Python)'
if (-not (Test-Path $Engine)) {
    $runtime = Join-Path $Root 'runtime'
    New-Item -ItemType Directory -Force $runtime | Out-Null
    # Downloaded outside runtime/: the extraction writes its own copy of the package there.
    $msi = Join-Path $env:TEMP 'starfall-freefall-0.3.0.msi'
    Download $FreefallMsi $msi
    $hash = (Get-FileHash $msi -Algorithm SHA256).Hash.ToLower()
    if ($hash -ne $FreefallSha256) { Remove-Item $msi; throw "Freefall package checksum mismatch ($hash)" }
    # Administrative extraction: files only, nothing installed or registered.
    $log = Join-Path $env:TEMP 'starfall-freefall-extract.log'
    $run = Start-Process msiexec.exe -Wait -PassThru -ArgumentList '/a', "`"$msi`"", '/qn', "TARGETDIR=`"$runtime`"", '/l*v', "`"$log`""
    if ($run.ExitCode -ne 0) { throw "Extracting the Freefall package failed (msiexec $($run.ExitCode)); see $log" }
    Remove-Item $msi
    Get-ChildItem $runtime -Filter *.msi | Remove-Item
}
& $Engine -c "import freefall; print('   freefall', freefall.__version__ if hasattr(freefall, '__version__') else 'ok')"
if ($LASTEXITCODE) { throw 'The Freefall runtime does not start.' }

if (-not $SkipModels) {
    Step 'Speech models (hearing/models)'
    New-Item -ItemType Directory -Force $Models | Out-Null
    Model 'sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8'      # speech to text (English)
    Download "$Asr/silero_vad.onnx" (Join-Path $Models 'silero_vad.onnx')                     # when you speak
    New-Item -ItemType Directory -Force (Join-Path $Models 'speaker') | Out-Null
    Download "$Speaker/wespeaker_en_voxceleb_CAM++_LM.onnx" (Join-Path $Models 'speaker\wespeaker_en_voxceleb_CAM++_LM.onnx')  # your voiceprint
    Done 'Parakeet, Silero VAD, CAM++'
    if ($BenchModels) {
        foreach ($name in 'sherpa-onnx-moonshine-base-en-int8', 'sherpa-onnx-moonshine-tiny-en-int8', 'sherpa-onnx-whisper-base.en') { Model $name }
        foreach ($file in 'wespeaker_en_voxceleb_resnet34_LM.onnx', 'nemo_en_titanet_small.onnx') {
            Download "$Speaker/$file" (Join-Path $Models "speaker\$file")
        }
        Done 'bench models'
    }
}

Step 'Browser helper (built from desktop/BrowserControls.cs)'
$helper = Get-Item (Join-Path $Root 'desktop\Starfall.BrowserControls.exe') -ErrorAction SilentlyContinue
$helperSource = Get-Item (Join-Path $Root 'desktop\BrowserControls.cs')
if ($helper -and $helper.LastWriteTimeUtc -ge $helperSource.LastWriteTimeUtc) {
    Done 'desktop/Starfall.BrowserControls.exe is up to date'
} else {
    & (Join-Path $Root 'desktop\BuildBrowserControls.ps1')
    if ($LASTEXITCODE) { throw 'The browser helper did not build (needs the .NET Framework 4 compiler that ships with Windows).' }
    Done 'desktop/Starfall.BrowserControls.exe'
}

Step 'Native face (face/, Rust: the star, notes and glow at 60 fps)'
$cargo = Join-Path $env:USERPROFILE '.cargo\bin\cargo.exe'
$rustup = Join-Path $env:USERPROFILE '.cargo\bin\rustup.exe'
if (-not (Test-Path $cargo) -and $Rust) {
    # rustup, per user (no admin, nothing system-wide), checked against the published SHA-256
    $dist = 'https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe'
    $init = Join-Path $env:TEMP 'starfall-rustup-init.exe'
    Download $dist $init
    Download "$dist.sha256" "$init.sha256"
    $want = ((Get-Content "$init.sha256" -Raw) -split '\s+')[0].ToLower()
    $have = (Get-FileHash $init -Algorithm SHA256).Hash.ToLower()
    Remove-Item "$init.sha256"
    if ($have -ne $want) { Remove-Item $init; throw "rustup installer checksum mismatch ($have)" }
    & $init -y --profile minimal --default-toolchain none | Out-Null
    $code = $LASTEXITCODE; Remove-Item $init
    if ($code) { throw 'Installing Rust failed.' }
}
$face = Get-Item (Join-Path $Root 'desktop\starfall-face.exe') -ErrorAction SilentlyContinue
$faceSource = Get-ChildItem (Join-Path $Root 'face') -Recurse -File -Include *.rs, Cargo.toml, Cargo.lock |
    Where-Object { $_.FullName -notlike '*\target\*' } | Sort-Object LastWriteTimeUtc | Select-Object -Last 1
if ($face -and $faceSource -and $face.LastWriteTimeUtc -ge $faceSource.LastWriteTimeUtc) {
    Done 'desktop/starfall-face.exe is up to date'
} elseif (Test-Path $cargo) {
    # face/rust-toolchain.toml pins the GNU toolchain: it links on its own, no Visual Studio needed
    $previous = $ErrorActionPreference; $ErrorActionPreference = 'Continue'   # cargo reports progress on stderr
    & $rustup toolchain install stable-x86_64-pc-windows-gnu --profile minimal 2>&1 | Out-Null
    Push-Location (Join-Path $Root 'face')
    & $cargo build --release --quiet 2>&1 | Out-Null
    $built = -not $LASTEXITCODE
    Pop-Location
    $ErrorActionPreference = $previous
    if ($built) {
        Copy-Item (Join-Path $Root 'face\target\release\starfall-face.exe') (Join-Path $Root 'desktop\starfall-face.exe') -Force
        Done 'desktop/starfall-face.exe (Starfall.cmd starts it)'
    } else {
        Write-Host '   the native face did not build (run: cargo build --release in face\); Starfall draws its star with Python' -ForegroundColor Yellow
    }
} elseif (Test-Path (Join-Path $Root 'desktop\starfall-face.exe')) {
    Done 'desktop/starfall-face.exe (ready-built, from the release package)'
} else {
    Write-Host '   skipped: Rust is not installed (add -Rust to install it); Starfall draws its star with Python' -ForegroundColor Yellow
}

if ($Codex) {
    Step 'Codex CLI for a ChatGPT plan (optional)'
    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if (-not $npm) { throw 'Install Node.js, then: npm install -g @openai/codex  and  codex login' }
    $global = (& npm root -g).Trim()
    $exe = Get-ChildItem (Join-Path $global '@openai\codex') -Recurse -Filter codex.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $exe) { throw 'Codex CLI not found: npm install -g @openai/codex  then  codex login' }
    $target = Join-Path $Root 'desktop\codex'
    New-Item -ItemType Directory -Force $target | Out-Null
    Copy-Item $exe.FullName $target -Force
    $host2 = Join-Path $exe.DirectoryName 'codex-code-mode-host.exe'
    if (Test-Path $host2) { Copy-Item $host2 $target -Force }
    # Starfall only runs a Codex binary that nobody else can change: you, SYSTEM and Administrators only.
    & icacls $target /inheritance:r /grant:r "${env:USERNAME}:(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
    Get-ChildItem $target -File | ForEach-Object { & icacls $_.FullName /reset | Out-Null }
    Done "copied to desktop\codex (sign in once with: codex login)"
}

New-Item -ItemType Directory -Force (Join-Path $Root 'state') | Out-Null
Step 'Ready'
Write-Host '   Start:        Starfall.cmd  (a star appears at the bottom right; click it and talk)'
Write-Host '   Models/keys:  right-click the star > Settings (API keys are kept in Windows Credential Manager)'
Write-Host '   Your voice:   hearing\Record.cmd once, for the voiceprint that ignores other people (optional)'
