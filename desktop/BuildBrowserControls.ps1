$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$references = @(
    "/r:$framework\WPF\WindowsBase.dll",
    "/r:$framework\WPF\UIAutomationClient.dll",
    "/r:$framework\WPF\UIAutomationTypes.dll",
    "/r:$framework\System.Web.Extensions.dll",
    "/r:$framework\System.Drawing.dll",
    # Windows' own OCR (Windows.Media.Ocr) through the WinRT metadata that ships with Windows 10 and 11.
    "/r:$framework\System.Runtime.dll",
    "/r:$framework\System.Runtime.WindowsRuntime.dll",
    "/r:$env:WINDIR\System32\WinMetadata\Windows.Foundation.winmd",
    "/r:$env:WINDIR\System32\WinMetadata\Windows.Graphics.winmd",
    "/r:$env:WINDIR\System32\WinMetadata\Windows.Media.winmd",
    "/r:$env:WINDIR\System32\WinMetadata\Windows.Storage.winmd",
    "/r:$env:WINDIR\System32\WinMetadata\Windows.Globalization.winmd"
)
$source = Join-Path $PSScriptRoot 'BrowserControls.cs'
$output = Join-Path $PSScriptRoot 'Starfall.BrowserControls.exe'
& (Join-Path $framework 'csc.exe') /nologo /target:exe /platform:x64 "/out:$output" @references $source
exit $LASTEXITCODE
