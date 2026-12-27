$ErrorActionPreference = 'Stop'
$buildRoot = Join-Path $PSScriptRoot 'dev/build'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$stage = Join-Path $buildRoot $stamp
New-Item -ItemType Directory -Path $stage -Force | Out-Null
python -B -X utf8 -m PyInstaller --noconfirm --onefile --windowed --name C2Recover --log-level WARN --noupx --specpath $stage --workpath $stage --distpath $stage --icon "$PSScriptRoot/src/icon.ico" --add-data "$PSScriptRoot/src/icon.ico;." --add-data "$PSScriptRoot/src/catalog.json;." --add-data "$PSScriptRoot/src/signatures.json;." --exclude-module numpy --exclude-module scipy --exclude-module matplotlib --exclude-module IPython --exclude-module pydoc --exclude-module pytest "$PSScriptRoot/src/main.py"
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }
$exe = Join-Path $stage 'C2Recover.exe'
$smoke = Start-Process -WindowStyle Hidden -FilePath $exe -ArgumentList '--smoke-gui' -Wait -PassThru
if ($smoke.ExitCode -ne 0) { throw 'The packaged UI failed initialization' }
Copy-Item -LiteralPath $exe -Destination (Join-Path $PSScriptRoot 'C2Recover.exe') -Force
Copy-Item -LiteralPath $exe -Destination (Join-Path $PSScriptRoot 'C2Recover-1.4.2.exe') -Force
Get-Item -LiteralPath (Join-Path $PSScriptRoot 'C2Recover-1.4.2.exe') | Select-Object FullName,Length
