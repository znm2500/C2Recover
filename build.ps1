$ErrorActionPreference = 'Stop'
$buildRoot = Join-Path $PSScriptRoot 'dev/build'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$stage = Join-Path $buildRoot $stamp
New-Item -ItemType Directory -Path $stage -Force | Out-Null
python -B -X utf8 -m PyInstaller --noconfirm --onefile --windowed --name ConstructRecover --log-level WARN --noupx --specpath $stage --workpath $stage --distpath $stage --icon "$PSScriptRoot/src/icon.ico" --add-data "$PSScriptRoot/src/icon.ico;." --add-data "$PSScriptRoot/src/layers.png;." --add-data "$PSScriptRoot/src/c3_catalog.json;." --add-data "$PSScriptRoot/src/catalog.json;." --add-data "$PSScriptRoot/src/signatures.json;." --exclude-module numpy --exclude-module scipy --exclude-module matplotlib --exclude-module IPython --exclude-module pydoc --exclude-module pytest "$PSScriptRoot/src/main.py"
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }
$exe = Join-Path $stage 'ConstructRecover.exe'
$smoke = Start-Process -WindowStyle Hidden -FilePath $exe -ArgumentList '--smoke-gui' -Wait -PassThru
if ($smoke.ExitCode -ne 0) { throw 'The packaged UI failed initialization' }
Copy-Item -LiteralPath $exe -Destination (Join-Path $PSScriptRoot 'ConstructRecover.exe') -Force
$version = python -B -X utf8 "$PSScriptRoot/src/main.py" --version
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^ConstructRecover ([0-9.]+)$') { throw 'Cannot identify application version' }
$versioned = Join-Path $PSScriptRoot "ConstructRecover-$($Matches[1]).exe"
Copy-Item -LiteralPath $exe -Destination $versioned -Force
# Preserve existing shortcuts on upgrades from the C2-only build.
$legacyEntry = Join-Path $PSScriptRoot 'C2Recover.exe'
if (Test-Path -LiteralPath $legacyEntry -PathType Leaf) {
    Copy-Item -LiteralPath $exe -Destination $legacyEntry -Force
}
Get-Item -LiteralPath $versioned | Select-Object FullName,Length
