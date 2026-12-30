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

## Phase 2 - versioned dataset imports

Stewards and administrators can preview CSV and single-sheet Excel files, edit mappings, confirm a version and inspect row-level results. Analysts have read and export access within their organisation. See [the import guide](docs/ingestion.md) for limits, sample setup and API details.

### Verification

- Alembic 002 ran both on a fresh disposable database and over the existing Phase 1 schema. All three local services passed health checks. The steward sample endpoint returned seven datasets.
- Backend pytest passed 19 tests. They include XLSX trailing blanks, rejected CSV exports, duplicate and simultaneous submissions, transaction rollback, access boundaries and reproduction of synthetic data.
- Playwright passed 8 checks using Chromium at desktop and mobile viewport sizes. They cover mapping, preview, rejection reasons, CSV download, version selection, duplicate prevention and Phase 1 access controls.
- Ruff, pip check, TypeScript, Vite and Docker builds passed. The earlier test-client deprecation and Zod bundler warnings remain non-blocking.
- Seed 42 at a 0.04 per-row rate produced 802 labelled faults. The table below measures structural import validation, not detection of every injected business issue.

| Sample | Input | Accepted | Rejected |
| --- | ---: | ---: | ---: |
| Abt | 1,081 | 1,081 | 0 |
| Buy | 1,092 | 1,092 | 0 |
| Shipment lines | 10,324 | 10,324 | 0 |
| Synthetic products | 5,000 | 5,000 | 0 |
| Synthetic suppliers | 200 | 200 | 0 |
| Synthetic orders | 10,000 | 9,879 | 121 |
| Synthetic inventory | 5,000 | 5,000 | 0 |
| Total | 32,697 | 32,576 | 121 |

The rejected orders contained invalid dates. Another 4,126 shipment lines had freight notes and were accepted with warnings. Those notes remain available in the original rows. Test data was loaded into disposable databases. Sample files are prepared locally for interactive use.

## Phase 3 — Data quality

Added versioned column profiles, configurable business checks, dimension scores, anomaly evidence and issue drill-down. Migration 003 links profiles to saved runs. The [quality guide](docs/quality.md) documents the score, inputs, applicability rules, API and evaluation.

### Verification

- Ran ruff check, ruff format --check, uv lock --check --offline and python -m pip check in the project environment.
- Ran python -m pytest -q in backend. All 35 tests passed including permissions, cross-organisation isolation, idempotent retries, saved versions, catalogues, population identity, hand calculation, unavailable dimensions and the seven prepared imports. Starlette emitted a TestClient deprecation warning.
- Checked frontend formatting with Prettier and ran npm run build (TypeScript and Vite). Rollup discarded two misplaced Zod annotations.
- Built api and web with Docker Compose and ran scripts/test-browser.ps1 on an isolated database. All 10 desktop and mobile tests passed after scoping a test locator to the expanded profile. Both browsers verified the 94.81 score, record evidence, changed settings and reload behaviour.
- Ran python evaluate_quality.py in backend with seed 42 at a 4% injection rate. Hybrid checks found 30 of 37 labelled price spikes with 30 flags. Rules alone found none. Both found all 127 labelled negative quantities and all 118 labelled invalid dates with 128 and 121 flags respectively. Three measured fault types do not cover every injected fault.
- Verified the local Compose stack at migration 003 and checked the same-origin health endpoint.

### Limitations and next step

Runs execute synchronously. Real datasets lack labelled quality ground truth. Statistical signals require review. All issues start open and no source data is modified. Phase 4 will evaluate product matching on disjoint labelled groups.
