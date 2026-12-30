# Run from a new project terminal after generating .env.
$ErrorActionPreference = 'Stop'
& "$PSScriptRoot\..\dev.ps1"
Get-Content "$PSScriptRoot\..\.env" | Where-Object {$_ -match '^[A-Z_]+='} | ForEach-Object {
    $key,$val=$_ -split '=',2
    [Environment]::SetEnvironmentVariable($key,$val,'Process')
}
$env:DB_HOST='127.0.0.1'
$env:PGPORT=$env:DB_PORT
$env:API_ORIGIN="http://127.0.0.1:$env:API_PORT"
