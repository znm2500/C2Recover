param([ValidateSet('All','GUI','CLI')][string]$Target = 'All')
$ErrorActionPreference = 'Stop'
$buildRoot = Join-Path $PSScriptRoot 'dev/build'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$stage = Join-Path $buildRoot $stamp
New-Item -ItemType Directory -Path $stage -Force | Out-Null
$common = @(
    '-B','-X','utf8','-m','PyInstaller','--noconfirm','--onefile','--log-level','WARN','--noupx',
    '--specpath',$stage,'--workpath',$stage,'--distpath',$stage,'--icon',"$PSScriptRoot/src/icon.ico"
)
foreach ($file in @('c3_catalog.json','catalog.json','signatures.json')) {
    $common += @('--add-data',"$PSScriptRoot/src/$file;.")
}
foreach ($module in @('numpy','scipy','matplotlib','IPython','pydoc','pytest')) {
    $common += @('--exclude-module',$module)
}
$version = python -B -X utf8 "$PSScriptRoot/src/recover_cli.py" --version
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^ConstructRecover ([0-9.]+)$') { throw 'Cannot identify application version' }
$number = $Matches[1]
$names = @()
if ($Target -ne 'GUI') {
    python @common --console --name ConstructRecover-CLI --exclude-module tkinter --exclude-module desktop --exclude-module PIL.ImageTk "$PSScriptRoot/src/recover_cli.py"
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller CLI build failed' }
    $cli = Join-Path $stage 'ConstructRecover-CLI.exe'
    $probe = & $cli --json --version | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $probe.version -ne $number -or $probe.schema_version -ne 1) { throw 'The packaged CLI failed initialization' }
    $names += 'ConstructRecover-CLI'
}
if ($Target -ne 'CLI') {
    python @common --windowed --name ConstructRecover --add-data "$PSScriptRoot/src/icon.ico;." --add-data "$PSScriptRoot/src/layers.png;." "$PSScriptRoot/src/main.py"
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller GUI build failed' }
    $exe = Join-Path $stage 'ConstructRecover.exe'
    $smoke = Start-Process -WindowStyle Hidden -FilePath $exe -ArgumentList '--smoke-gui' -Wait -PassThru
    if ($smoke.ExitCode -ne 0) { throw 'The packaged UI failed initialization' }
    $names += 'ConstructRecover'
}
foreach ($name in $names) {
    $exe = Join-Path $stage "$name.exe"
    $versioned = Join-Path $PSScriptRoot "$name-$number.exe"
    Copy-Item -LiteralPath $exe -Destination (Join-Path $PSScriptRoot "$name.exe") -Force
    Copy-Item -LiteralPath $exe -Destination $versioned -Force
    Get-Item -LiteralPath $versioned | Select-Object FullName,Length
}
# Preserve existing shortcuts on upgrades from the C2-only build.
$legacyEntry = Join-Path $PSScriptRoot 'C2Recover.exe'
if ($Target -ne 'CLI' -and (Test-Path -LiteralPath $legacyEntry -PathType Leaf)) {
    Copy-Item -LiteralPath (Join-Path $stage 'ConstructRecover.exe') -Destination $legacyEntry -Force
}
