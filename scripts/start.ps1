$ErrorActionPreference='Stop'
Push-Location (Split-Path $PSScriptRoot)
try {
    if(!(Test-Path .env)){
        python scripts/configure.py
        if($LASTEXITCODE){throw 'Could not create configuration'}
    }
    docker compose up -d --build --wait
    if($LASTEXITCODE){throw 'Compose failed. See docker compose logs'}
    if($args -contains '-Seed'){
        docker compose run --rm --no-deps seed
        if($LASTEXITCODE){throw 'Seed failed'}
    }
    docker compose ps
} finally { Pop-Location }
