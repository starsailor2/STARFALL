$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$references = @(
    "/r:$framework\WPF\WindowsBase.dll",
    "/r:$framework\WPF\UIAutomationClient.dll",
    "/r:$framework\WPF\UIAutomationTypes.dll",
    "/r:$framework\System.Web.Extensions.dll"
)
$source = Join-Path $PSScriptRoot 'BrowserControls.cs'
$output = Join-Path $PSScriptRoot 'Starfall.BrowserControls.exe'
& (Join-Path $framework 'csc.exe') /nologo /target:exe /platform:x64 "/out:$output" @references $source
exit $LASTEXITCODE
