# Project progress

## Phase 0 — repository setup

The existing clone started clean on main. Local HEAD matched origin HEAD at 7e00ca8. The original MIT license is preserved. This setup covers repository documentation and configuration only.

| Tool | Verified version |
| --- | --- |
| Git | 2.52.0.windows.1 |
| Python | 3.12.13 in .venv, 3.13.0 system default |
| Node.js | 24.24.0 LTS for this project, 23.11.0 system default |
| npm | 11.21.3 for this project, 10.9.2 system default |
| Docker CLI and engine | 29.6.2, Docker Desktop running |
| Docker Compose | 5.3.1 |

## Development preflight

Run `.\dev.ps1` in a new PowerShell terminal at the repository root to select the project tools. System defaults are unchanged.

- Python 3.12.13 from uv in the ignored .venv. The SSL and SQLite imports and pip check passed.
- Node 24.24.0 LTS under LocalAppData/SupplyGuard/tools. The official ZIP checksum matched and npm 11.21.3 passed npm ping.
- Docker Compose started an isolated pgvector/pgvector:pg16 database. PostgreSQL 16.14 loaded vector 0.8.6. The distance between [1,2] and [4,6] was 5. The temporary container and volume were removed.
- GitHub read access verified with git ls-remote. No push attempted.

## Phase 1 - foundation

The React workspace supports source registration, read-only analyst access, an administrator directory and sign-out. The API implements Argon2id login, refresh rotation, expiry, logout, CSRF checks and tenant-scoped transactions. Demo accounts belong to one organisation per login. Multi-workspace account selection and production identity management remain outside the current implementation.

| Check | Observed result |
| --- | --- |
| python -m pytest -q | 5 passed on a separate PostgreSQL database, including repeated migration and seed, permissions, invalid sessions, lineage and pgvector |
| ruff check and ruff format --check | Passed |
| python -m pip check | No broken requirements |
| npm run build | TypeScript and Vite passed on Windows and in Docker |
| scripts/test-browser.ps1 | 6 Chromium checks passed on a fresh Compose database, at 1440x900 and 390x844 |
| docker compose build api web | Built both images |

The test client reported an httpx deprecation warning. Vite removed two unsupported comments from Zod during bundling. The browser tests covered Chromium and mobile viewport emulation. They did not run on physical mobile devices.

## Next step

Phase 2 will import and map datasets. No ingestion, model inference, automated remediation or analytics copilot is enabled yet.
