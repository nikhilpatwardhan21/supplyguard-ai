# Run after building the local Compose images. All writes use a fresh volume.
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot)
$project = "sgtest" + [guid]::NewGuid().ToString("N").Substring(0,10)
$old = @{}
foreach($key in 'DB_PORT','API_PORT','WEB_PORT','DEMO_PASSWORD','TEST_URL'){
    $old[$key] = [Environment]::GetEnvironmentVariable($key)
}
function Invoke-CheckStack {
    docker compose -p $project @args
    if($LASTEXITCODE){ throw "Failed Compose step: $args" }
}
try {
    $env:DB_PORT = '5459'
    $env:API_PORT = '8019'
    $env:WEB_PORT = '5181'
    $env:TEST_URL = 'http://127.0.0.1:5181'
    $env:DEMO_PASSWORD = [guid]::NewGuid().ToString('N')
    Invoke-CheckStack up -d --no-build --wait api
    Invoke-CheckStack run --rm --no-deps seed
    Invoke-CheckStack up -d --no-deps --wait --no-build web
    $npm = if ($env:OS -eq "Windows_NT") { "npm.cmd" } else { "npm" }
    & $npm --prefix frontend test
    if($LASTEXITCODE){throw 'Browser test failed'}
} finally {
    docker compose -p $project down -v
    foreach($key in $old.Keys){[Environment]::SetEnvironmentVariable($key,$old[$key])}
    Pop-Location
}
