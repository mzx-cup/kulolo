param([string]$BuildPython)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (!$BuildPython) { $BuildPython = Join-Path $root '.venv/Scripts/python.exe' }
$BuildPython = (Resolve-Path -LiteralPath $BuildPython).Path
$localSdk = Join-Path $root '.dsh-tmp/dotnet-sdk/dotnet.exe'
$dotnet = if (Test-Path -LiteralPath $localSdk) { $localSdk } else { (Get-Command dotnet.exe).Source }
$env:DOTNET_CLI_HOME = Join-Path $root '.dsh-tmp/dotnet-home'
$temp = Join-Path $root '.dsh-tmp/desktop-build-temp'
New-Item -ItemType Directory -Path $temp -Force | Out-Null
$env:TEMP = $temp
$env:TMP = $temp
$env:NUGET_HTTP_CACHE_PATH = Join-Path $temp 'nuget-http'
$env:NUGET_PACKAGES = Join-Path $root '.dsh-tmp/desktop-nuget-cache'
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
$stage = Join-Path $root ('dist/desktop-' + [DateTime]::Now.ToString('yyyyMMdd-HHmmss'))
$app = Join-Path $stage 'app'
$backend = Join-Path $stage 'backend-build'

Push-Location $root
try {
    if (!(Test-Path -LiteralPath 'web-src/node_modules/vite/bin/vite.js')) {
        & npm.cmd --prefix web-src ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & npm.cmd --prefix web-src run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $BuildPython build_exe.py --out $backend
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $version = (& $BuildPython -c "import app_version; print(app_version.VERSION)").Trim()
    & $dotnet publish desktop/PhoneRemote.Desktop.csproj -c Release -r win-x64 --self-contained true "-p:Version=$version" -o $app
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $BuildPython -c "import shutil, sys; shutil.copytree(sys.argv[1], sys.argv[2], dirs_exist_ok=True)" (Join-Path $backend '手机遥控台') (Join-Path $app 'backend')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $BuildPython -c "from pathlib import Path; import app_version, release, sys; v=app_version.VERSION; setup=release.build_setup(v, Path(sys.argv[1]).resolve(), f'phone-remote-setup-v{v}'); release.write_github_manifest(v, setup)" $app
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
