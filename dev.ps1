# Run from PowerShell with .\dev.ps1 to select tools for this terminal only.
$venvPath = Join-Path $PSScriptRoot '.venv'
$nodePath = Join-Path $env:LOCALAPPDATA 'SupplyGuard\tools\node-v24.24.0-win-x64'
if (!(Test-Path "$venvPath\Scripts\python.exe")) { throw 'Create .venv using Python 3.12 first.' }
if (!(Test-Path "$nodePath\node.exe")) { $nodePath = Split-Path (Get-Command node.exe -ErrorAction Stop).Source }
if ((& "$nodePath\node.exe" -p "process.versions.node.split('.')[0]") -ne '24') { throw 'Install Node 24 LTS first.' }
if ((& "$venvPath\Scripts\python.exe" -c "import sys;print(sys.version_info[:2]==(3,12))") -ne 'True') { throw 'Expected Python 3.12 in .venv.' }
$env:VIRTUAL_ENV = $venvPath
$env:Path = "$venvPath\Scripts;$nodePath;" + (($env:Path.Split(';') | Where-Object { $_ -ne "$venvPath\Scripts" -and $_ -ne $nodePath }) -join ';')
python --version
node --version
npm.cmd --version
