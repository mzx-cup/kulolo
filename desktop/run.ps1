param([switch]$Dev)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$privateSdk = Join-Path $env:LOCALAPPDATA 'PhoneRemoteDev/dotnet/dotnet.exe'
$workspaceSdk = Join-Path $root '.dsh-tmp/dotnet-sdk/dotnet.exe'
$dotnet = if (Test-Path -LiteralPath $workspaceSdk) { $workspaceSdk }
    elseif (Test-Path -LiteralPath $privateSdk) { $privateSdk }
    else { (Get-Command dotnet.exe).Source }
$hasSdk = [bool]((& $dotnet --list-sdks) -match '^10\.')
$localPreview = Join-Path $PSScriptRoot 'bin/local-preview/PhoneRemote.Desktop.dll'
if (!$hasSdk -and !(Test-Path -LiteralPath $localPreview)) {
    throw 'The desktop preview requires the .NET 10 SDK.'
}
if ($Dev -and !(Test-Path -LiteralPath (Join-Path $root 'web-src/node_modules/vite/bin/vite.js'))) {
    Push-Location (Join-Path $root 'web-src')
    try {
        & npm.cmd ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } finally { Pop-Location }
}
$appArgs = @($root)
if ($Dev) { $appArgs += '--dev' }
if ($hasSdk) {
    $sdkTemp = Join-Path $root '.dsh-tmp/desktop-build-temp'
    New-Item -ItemType Directory -Path $sdkTemp -Force | Out-Null
    $env:TEMP = $sdkTemp
    $env:TMP = $sdkTemp
    $env:NUGET_HTTP_CACHE_PATH = Join-Path $sdkTemp 'nuget-http'
    $env:DOTNET_CLI_HOME = Join-Path $root '.dsh-tmp/dotnet-home'
    $env:NUGET_PACKAGES = Join-Path $root '.dsh-tmp/desktop-nuget-cache'
    & $dotnet run --project (Join-Path $PSScriptRoot 'PhoneRemote.Desktop.csproj') -- @appArgs
} else {
    & $dotnet $localPreview @appArgs
}
exit $LASTEXITCODE
