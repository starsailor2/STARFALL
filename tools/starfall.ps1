<#
The `starfall` command (bin\starfall.cmd runs this).

    starfall                 start Starfall (the star appears at the bottom right)
    starfall stop            stop it
    starfall update          get the latest release (your settings, voiceprint and downloads stay)
    starfall version         this version, and the latest one on GitHub
    starfall doctor          check every part, change nothing
    starfall setup [-Codex]  run setup.ps1 again, with its options
    starfall uninstall       remove Starfall, its shortcut and this command
#>
param([Parameter(Position = 0)][string]$Command = 'start', [Parameter(ValueFromRemainingArguments = $true)]$Rest)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$Root = Split-Path $PSScriptRoot -Parent
$Repo = 'starsailor2/STARFALL'
$Bin = Join-Path $Root 'bin'
$Shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Starfall.lnk'
$Version = (Get-Content (Join-Path $Root 'VERSION') -ErrorAction SilentlyContinue | Select-Object -First 1)
if (-not $Version) { $Version = 'unknown (a source copy)' }

function Say($text, $color = 'Gray') { Write-Host "  $text" -ForegroundColor $color }

function Get-StarfallProcess {
    # Only Starfall's own programs: one run from this folder (face, helper, engine, Codex), or a Python running
    # one of its scripts. Never an editor or terminal that merely has this folder open.
    # (By name too: the installer's own uninstaller also runs from this folder and must be left alone.)
    $scripts = (Join-Path $Root 'desktop\'), (Join-Path $Root 'hearing\')
    $names = 'starfall-face.exe', 'Starfall.BrowserControls.exe', 'codex.exe', 'codex-code-mode-host.exe', 'python.exe', 'pythonw.exe'
    Get-CimInstance Win32_Process | Where-Object {
        $p = $_
        $p.ProcessId -ne $PID -and (
            ($names -contains $p.Name -and $p.ExecutablePath -and $p.ExecutablePath.StartsWith($Root + '\', 'OrdinalIgnoreCase')) -or
            ($p.Name -like 'python*.exe' -and $p.CommandLine -and
             @($scripts | Where-Object { $p.CommandLine.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 }).Count))
    }
}

function Test-Running {
    [bool](Get-StarfallProcess | Where-Object { $_.Name -eq 'starfall-face.exe' -or $_.CommandLine -like '*starfall.py*' })
}

function Stop-Starfall {
    $ErrorActionPreference = 'Continue'   # taskkill's messages are not failures
    $found = @(Get-StarfallProcess)
    foreach ($p in $found) { & taskkill /PID $p.ProcessId /T /F 2>$null | Out-Null }
    if ($found) { Start-Sleep -Milliseconds 500 }
    $found.Count
}

function Get-UserPath {
    $key = Get-Item 'HKCU:\Environment'
    [string]$key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
}

function Set-UserPath($value) {
    Set-ItemProperty 'HKCU:\Environment' -Name Path -Value $value -Type ExpandString
    # Tell Windows (Explorer, new terminals) that the environment changed.
    [Environment]::SetEnvironmentVariable('STARFALL_REFRESH', '1', 'User')
    [Environment]::SetEnvironmentVariable('STARFALL_REFRESH', $null, 'User')
}

function Register-Starfall {
    $parts = @((Get-UserPath) -split ';' | Where-Object { $_ })
    if ($parts -notcontains $Bin) { Set-UserPath ((@($parts) + $Bin) -join ';') }
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($Shortcut)
    $link.TargetPath = Join-Path $Root 'Starfall.cmd'
    $link.Arguments = ''   # an older shortcut may carry arguments of its own
    $link.WorkingDirectory = $Root
    $link.IconLocation = Join-Path $Root 'desktop\starfall.ico'
    $link.WindowStyle = 7   # minimized: the console only flashes by
    $link.Description = 'Starfall: click the star and talk'
    $link.Save()
}

function Unregister-Starfall {
    $parts = @((Get-UserPath) -split ';' | Where-Object { $_ })
    if ($parts -contains $Bin) { Set-UserPath (($parts | Where-Object { $_ -ne $Bin }) -join ';') }
    if (Test-Shortcut) { Remove-Item $Shortcut -Force }   # only our own: never a shortcut to another copy
}

function Get-Latest {
    # The newest release's version; 'none' when nothing is published yet; $null when GitHub cannot be reached.
    try {
        $release = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases/latest" -TimeoutSec 10 -UseBasicParsing
        $release.tag_name.TrimStart('v')
    } catch {
        if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 404) { 'none' } else { $null }
    }
}

function Test-Shortcut {
    if (-not (Test-Path $Shortcut)) { return $false }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($Shortcut)
    $link.TargetPath -eq (Join-Path $Root 'Starfall.cmd')
}

function Show-Doctor {
    $ErrorActionPreference = 'Continue'   # a check that fails reports, it does not stop
    $script:bad = 0
    function Check($name, $pass, $hint, [switch]$Optional) {
        if ($pass) { Say "ok    $name" 'Green' }
        elseif ($Optional) { Say "--    $name  ($hint)" 'DarkGray' }
        else { Say "MISS  $name  ($hint)" 'Yellow'; $script:bad++ }
    }
    Say "Starfall $Version in $Root" 'Cyan'
    $os = [Environment]::OSVersion.Version
    Check 'Windows 10 or 11, 64-bit' ([Environment]::Is64BitOperatingSystem -and $os.Major -ge 10) 'Starfall needs 64-bit Windows 10 or 11'
    $python = Join-Path $Root '.venv\Scripts\python.exe'
    $pyOk = $false
    if (Test-Path $python) { & $python -c "import tkinter, sherpa_onnx, sounddevice, soundfile, numpy, PIL" 2>$null; $pyOk = -not $LASTEXITCODE }
    Check 'Python environment (.venv)' $pyOk 'run: starfall setup'
    Check 'Freefall engine (runtime\)' (Test-Path (Join-Path $Root 'runtime\PFiles64\Freefall\brain\python\python.exe')) 'run: starfall setup'
    $models = Join-Path $Root 'hearing\models'
    Check 'Speech models (Parakeet, Silero VAD, CAM++)' ((Test-Path "$models\sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8") -and (Test-Path "$models\silero_vad.onnx") -and (Test-Path "$models\speaker\wespeaker_en_voxceleb_CAM++_LM.onnx")) 'run: starfall setup'
    Check 'Browser helper' (Test-Path (Join-Path $Root 'desktop\Starfall.BrowserControls.exe')) 'run: starfall setup'
    Check 'Native face (60 fps star)' (Test-Path (Join-Path $Root 'desktop\starfall-face.exe')) 'optional; the release package includes it' -Optional
    Check 'Codex CLI for a ChatGPT plan' (Test-Path (Join-Path $Root 'desktop\codex\codex.exe')) 'optional: starfall setup -Codex' -Optional
    if ($pyOk) {
        $mic = & $python -c "import sounddevice as sd; d=sd.query_devices(kind='input'); print(d['name'])" 2>$null
        Check "Microphone: $mic" (-not $LASTEXITCODE -and $mic) 'plug in or enable a microphone in Windows sound settings'
    }
    Check 'The starfall command on PATH' (@((Get-UserPath) -split ';') -contains $Bin) 'run: starfall register' -Optional
    Check 'Start Menu shortcut to this copy' (Test-Shortcut) 'run: starfall register' -Optional
    if (Test-Running) { Say 'Starfall is running.' 'Green' } else { Say 'Starfall is not running. Start it with: starfall' }
    $latest = Get-Latest
    if ($latest -and $latest -ne 'none' -and $latest -ne $Version) { Say "Version $latest is available: starfall update" 'Cyan' }
    if ($script:bad) { Say "$($script:bad) part(s) missing. Most are fixed by: starfall setup" 'Yellow'; exit 1 }
    Say 'Everything Starfall needs is here. Models and API keys: right-click the star > Settings.' 'Green'
}

switch ($Command.ToLower()) {
    { $_ -in 'start', 'run', 'open' } {
        if (Test-Running) { Say 'Starfall is already running: the star is at the bottom right of your screen.'; break }
        & cmd /c (Join-Path $Root 'Starfall.cmd')
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        Say 'Starfall started: click the star (or press Ctrl+Space) and talk.' 'Green'
    }
    'stop' {
        $count = Stop-Starfall
        if ($count) { Say 'Starfall stopped.' 'Green' } else { Say 'Starfall was not running.' }
    }
    { $_ -in 'update', 'upgrade' } {
        $was = Test-Running
        if ($was) { Say 'Stopping Starfall for the update...'; Stop-Starfall | Out-Null }
        $env:STARFALL_DIR = $Root
        if ($Rest) { $env:STARFALL_VERSION = [string]$Rest[0] }
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'install.ps1')
        $code = $LASTEXITCODE
        if (-not $code -and $was) { & cmd /c (Join-Path $Root 'Starfall.cmd') }
        exit $code
    }
    { $_ -in 'version', '--version', '-v' } {
        Say "Starfall $Version"
        $latest = Get-Latest
        if (-not $latest) { Say 'Could not reach GitHub to check for a newer version.' 'DarkGray' }
        elseif ($latest -eq 'none') { Say 'No release is published on GitHub yet.' 'DarkGray' }
        elseif ($latest -eq $Version) { Say 'This is the latest release.' 'Green' }
        else { Say "Latest release: $latest. Get it with: starfall update" 'Cyan' }
    }
    'doctor' { Show-Doctor }
    'setup' {
        $args2 = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $Root 'setup.ps1')) + @($Rest | Where-Object { $_ })
        & powershell @args2
        if (-not $LASTEXITCODE) { Register-Starfall }
        exit $LASTEXITCODE
    }
    'register' { Register-Starfall; Say "Added the starfall command and the Start Menu shortcut." 'Green' }
    'unregister' { Unregister-Starfall }
    'uninstall' {
        $uninstaller = Join-Path $Root 'unins000.exe'
        Say "This removes Starfall from $Root, including your settings and voiceprint in state\." 'Yellow'
        Say 'API keys stay in Windows Credential Manager until you remove them there.' 'DarkGray'
        if ((Read-Host '  Type yes to remove it') -ne 'yes') { Say 'Nothing removed.'; break }
        Stop-Starfall | Out-Null
        if (Test-Path $uninstaller) {
            # Installed with Starfall-Setup.exe: its uninstaller also clears the Apps list entry.
            Start-Process $uninstaller -ArgumentList '/SILENT'
            break
        }
        Unregister-Starfall
        # This script lives in the folder it removes, so a separate window finishes the job.
        Start-Process cmd.exe -WindowStyle Hidden -ArgumentList '/c', "timeout /t 2 >nul & rmdir /s /q `"$Root`""
        Say 'Starfall is removed.' 'Green'
    }
    { $_ -in 'help', '--help', '-h', '/?' } {
        Get-Content $PSCommandPath -TotalCount 10 | Select-Object -Skip 1 | ForEach-Object { Write-Host $_ }
        Write-Host '    starfall register        add the Start Menu shortcut and the starfall command (installers do this)'
    }
    default { Say "Unknown command: $Command. See: starfall help" 'Yellow'; exit 2 }
}
