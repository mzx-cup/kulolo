param(
    [string]$BuildPython,
    # 只把宿主 + 后端拼到 dist\desktop-<时间戳>\app 就停，不编译安装包。
    # 给 release.py 用：它拿到 stage 路径后自己决定叫什么名字、要不要发 GitHub 清单。
    [switch]$StageOnly,
    # 复用 dist\手机遥控台（release.py 刚跑过 build_exe.py 时用），省一次 1~3 分钟的 PyInstaller
    [switch]$SkipBackend,
    # 前端产物已由调用方构建过，别重复 npm run build（它必须在 build_exe.py 之前跑，否则后端里的 web/ 是旧的）
    [switch]$SkipWeb
)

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
# 构建机的 Roaming\NuGet\NuGet.Config 可能无读取权限；隔离 NuGet 用户配置。
$env:APPDATA = $temp
$nugetConfig = Join-Path $temp 'NuGet.Config'
Set-Content -LiteralPath $nugetConfig -Encoding UTF8 -Value '<configuration><packageSources><clear /><add key="nuget.org" value="https://api.nuget.org/v3/index.json" /></packageSources></configuration>'
$stage = Join-Path $root ('dist/desktop-' + [DateTime]::Now.ToString('yyyyMMdd-HHmmss'))
$app = Join-Path $stage 'app'
$backend = Join-Path $stage 'backend-build'

Push-Location $root
try {
    if (!$SkipWeb) {
        if (!(Test-Path -LiteralPath 'web-src/node_modules/vite/bin/vite.js')) {
            & npm.cmd --prefix web-src ci --no-audit --no-fund
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        & npm.cmd --prefix web-src run build
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    if ($SkipBackend) {
        $reuse = Join-Path $root 'dist/手机遥控台'
        if (!(Test-Path -LiteralPath (Join-Path $reuse '_manifest.json'))) {
            Write-Error "-SkipBackend 需要先跑过 build_exe.py（$reuse\_manifest.json 不存在）"
            exit 1
        }
        Write-Output "BACKEND=reused $reuse"
    } else {
        & $BuildPython tools/build/build_exe.py --out $backend
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    $version = (& $BuildPython -c "from app.infra import app_version; print(app_version.VERSION)").Trim()
    & $dotnet publish desktop/PhoneRemote.Desktop.csproj -c Release -r win-x64 --self-contained true "-p:Version=$version" "-p:RestoreConfigFile=$nugetConfig" -o $app
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $src = if ($SkipBackend) { Join-Path $root 'dist/手机遥控台' } else { Join-Path $backend '手机遥控台' }
    & $BuildPython -c "import shutil, sys; shutil.copytree(sys.argv[1], sys.argv[2], dirs_exist_ok=True)" $src (Join-Path $app 'backend')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    # WebView2 数据目录的第四级候选就落在程序目录，正常机器上不该有；
    # 构建机如果跑过一次宿主就会留下 .webview2，绝不能打进安装包。
    $wv = Join-Path $app '.webview2'
    if (Test-Path -LiteralPath $wv) { Remove-Item -LiteralPath $wv -Recurse -Force }
    if ($StageOnly) {
        Write-Output "STAGE=$app"
        Write-Output "VERSION=$version"
        exit 0
    }
    & $BuildPython -c "from pathlib import Path; import sys; from app.infra import app_version; from tools.build import release; v=app_version.VERSION; setup=release.build_setup(v, Path(sys.argv[1]).resolve(), f'phone-remote-setup-v{v}'); release.write_github_manifest(v, setup)" $app
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
