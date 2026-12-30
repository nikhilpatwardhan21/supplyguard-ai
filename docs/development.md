# Local development

Use Docker Desktop with Linux containers. All host ports bind to loopback. Keep the generated .env private. The helper creates separate random database passwords, session secret and demo password. The generated credentials belong to this local volume. Preserve them across restarts. Changing .env alone will not rotate existing database passwords.

## Windows with Docker

From the repository root in PowerShell, with Python available, run:

```powershell
.\scripts\start.ps1 -Seed
```

For other platforms, run the equivalent commands below. Only run configure.py on first setup.

```sh
python scripts/configure.py
docker compose up -d --build --wait
docker compose run --rm --no-deps seed
docker compose ps
```

Open http://127.0.0.1:5180 and use the accounts in the README. The API docs are at http://127.0.0.1:8018/docs. A successful migrate job exits with code 0. The API waits for the migration and the web container waits for a healthy API. Use docker compose logs api migrate for failures and docker compose down to stop while keeping the volume.

## Run API and Vite on Windows

Prerequisites are uv, CPython 3.12, Node 24 and npm. Use a dedicated PostgreSQL 16 cluster with pgvector on 127.0.0.1 and a database named supplyguard. The following uses the Compose database, or substitute a dedicated native cluster configured with the same credentials and port. Stop the other API first to free port 8018.

```powershell
# First time only, skip each item that already exists
python scripts/configure.py
uv venv --python 3.12 --seed .venv
npm.cmd --prefix frontend ci

# API terminal, from root
docker compose up -d --wait db
.\scripts\native.ps1
Set-Location backend
uv sync --active --frozen
python -m app.migrate
python -m app.seed
python -m uvicorn app.main:app --host 127.0.0.1 --port $env:API_PORT

# Second terminal, from root
.\dev.ps1
npm.cmd --prefix frontend run dev
```

Open http://127.0.0.1:5173. The Vite proxy uses port 8018 unless API_ORIGIN is overridden. Use the same hostname throughout. The native helper loads development secrets into the current process. Use a dedicated terminal and close it when finished.

## Reproduce the checks

Start the Compose database and install development dependencies as above. In PowerShell run:

```powershell
.\scripts\native.ps1
Push-Location backend
ruff check
ruff format --check
python -m pytest -q
Pop-Location
npm.cmd --prefix frontend run build
Push-Location frontend
npx.cmd playwright install chromium --only-shell
Pop-Location
docker compose build api web
.\scripts\test-browser.ps1
```

The API tests create a unique local database and remove it on exit. The browser script creates an independent Compose project on 5459, 8019 and 5181. It uses a fresh demo password and removes only that test project and its volume. Run it against the locally built images. Screenshots are under frontend/test-results.

If Python dependencies change, update uv.lock and export the hashed runtime file in backend with `uv export --frozen --no-dev --no-emit-project -o requirements.txt`. Keep npm's package-lock.json in sync with package.json.

## Session model

Sign in via same-origin POST /api/v1/auth/login with JSON and X-SupplyGuard set to web. The browser uses an HttpOnly SameSite Strict session cookie. Each authenticated write sends the X-CSRF-Token from the session profile. Sessions rotate on refresh, expire after 30 minutes and have an eight-hour absolute limit. Production mode forces secure cookies. This demo is for local development only. Before hosting it, plan TLS, account lifecycle management, rate limiting and secret rotation. No external model or paid service is required.
