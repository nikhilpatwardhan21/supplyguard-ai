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

Runs execute synchronously. Real datasets lack labelled quality ground truth. Statistical signals require review. All issues start open and no source data is modified. Phase 4 evaluates product matching on disjoint labelled groups.

## Phase 4 — Product matching and review

Added versioned comparisons, a side-by-side reviewer workspace and migration 004. Users can flag pairs for investigation, defer them, request merge review or mark them distinct. The app records these decisions without changing either product. The [matching report](docs/matching.md) explains setup, evaluation, assumptions, failed examples and limitations.

### Verification

- Verified pinned MiniLM files with python scripts/download_minilm.py. Local inference uses ONNX Runtime and pgvector. The repository excludes weights, uploaded records and evaluation labels.
- Ran python evaluate_matches.py using seed 42 and disjoint connected components. The hybrid found 220/220 held-out links at rank five. Logistic F1 was 85.71%. Forest F1 was 87.44%. Classification targets remain unmet. Calibration emitted a scikit-learn warning about future removal of the C parameter.
- Ran python evaluate_quality.py and checked all 802 direct injections after expanding its offline report. Hybrid checks caught 30/37 spikes. Three unsupported fault types accounted for 249 injections.
- Ran Ruff checks and formatting, uv lock --check --offline, pip check and python -m pytest -q -s --tb=short. All 39 backend tests passed. A full-catalogue API run created 21,620 candidates in 27.83 seconds in an isolated database.
- Ran Prettier, TypeScript and the Vite production build. Rollup discarded two misplaced Zod annotations. Rebuilt both Compose images. All 12 tests in scripts/test-browser.ps1 passed after hiding stale comparisons while a new one runs.
- Updated the local stack and verified migration 004, healthy containers, connected PostgreSQL, pgvector 0.8.6 and HTTP 200 from /matching.

### Limitations and next step

Comparisons are synchronous and limited to 2,000 accepted rows per side. The local JSON ranker uses logistic regression. Random forest remains an evaluation baseline. Ambiguous and strong pairs both need review. Phase 5 will add durable investigations and approved versioned corrections.

### Phase 4 review feedback

Review requests saved correctly, but the changed status could be offscreen. The expanded pair now shows saving, success and failure feedback beside the actions. The current decision stays highlighted. A filtered list explains when a saved pair leaves the view. Rebuilt the web image and ran scripts/test-browser.ps1 on disposable data. All 12 browser tests passed, including all four decisions, reload persistence and status filtering on desktop and mobile. Verified the local web bundle and API health. Investigate and Merge review still set statuses only. Phase 5 will handle the follow-up workflows.

## Phase 5 — Investigation and approval

Implemented LangGraph routing with typed state, PostgreSQL checkpoints, review decisions, reversible record revisions and canonical product links. The [approval guide](docs/approvals.md) includes a worked example, API contract, recovery procedure and limitations. Approval performs optimistic version checks and locks affected records through their datasets. Metrics refresh in a separate transaction after the write commits.

### Verification

- Ran Ruff checks and formatting, uv lock --check --offline and python -m pip check. The Python 3.12 environment and dependency lock passed.
- Ran python -m pytest -q --tb=short against an isolated database. All 45 tests passed. Tests include organisation boundaries, stale reviews, duplicate requests, concurrent approve versus reject, reversal, conflict acknowledgement, post-commit interruption, invalid modifications and the optional provider fallback.
- Started two separate Python processes with the same disposable PostgreSQL database. The first saved a proposal. The second found the same thread after restart, approved the proposal and verified revision 2. The database was removed after the check.
- Built the API and web images with Docker Compose. The frontend production build runs TypeScript and Vite. Ran scripts/test-browser.ps1 on a separate temporary stack for desktop and mobile. All 12 browser tests passed. Reviewed the comparison screenshots. The browser tests cover deferral, reload, approval, changed quality metrics, reversal and marking a pair distinct.

### Limitations and next step

Explanations are rule-based unless a local provider is configured. The Ollama adapter was tested using simulated responses. No live model was needed. Rejected imports must be repaired in a new upload. An approved merge links two accepted source records. There is no automatic merge. Phase 6 will add the read-only SQL analytics copilot.

## Phase 6 — Read-only SQL copilot

Added a versioned glossary of 22 metrics, a deterministic offline planner, seven restricted reporting views and an authenticated SQL copilot workspace. The [analytics guide](docs/analytics.md) describes how imports, permissions, dates, duplicate pairs, currency and excluded records affect the answers. The app retains redacted per-member context and feedback. No model credentials are needed.

### Verification

- Ran python -m pytest -q -s -x --tb=short on disposable PostgreSQL 16 with pgvector. All 48 tests in that run passed, including the 21,620-pair catalogue and approval retries. An earlier run was stopped during a slow catalogue read. Migration 006 adds indexes for revision, quality and review lookups.
- Added two further tests and ran python -m pytest -q -s tests/test_analytics.py. All five analytics tests passed, including same-workspace history isolation, session revocation, zero denominators and the public shipment sample. This brings coverage across the runs to 50 distinct backend tests.
- The direct CSV grouping and the API agreed on 798 late out of 7,020 eligible vendor/shipment groups in 10,324 SCMS lines. Ten inconsistent schedules were excluded. This result uses the latest delivery on a shipment and the supplied scheduled date.
- The offline synthetic benchmark passed 70 of 70 cases with 56 supported answers, 14 clarification, unavailable or access cases, and 10 held-out wordings across the two categories. All supported plans executed and matched the ordered reference values and measures. P50 was 89.825 ms and P95 was 171.68 ms in the final analytics run. The first benchmark clarified “Unresolved duplicates by system” because it missed a plural. The corrected parser passed that example. No LLM run, token consumption or inference cost was measured.
- Checked uv lock --check --offline, python -m pip check, Ruff checks and formatting, Prettier and npm run build. All passed. Rollup removed two Zod annotations. Playwright passed 14 desktop and mobile tests on an isolated native stack, including CSV download, SQL inspection, feedback and context changes. Rebuilt both Docker images with docker compose build api web and reran scripts/test-browser.ps1 on a disposable Compose stack. All 14 checks passed in 32.5 seconds.

### Limitations and next step

The benchmark is a small, controlled set of questions. Keyword matching can misinterpret unfamiliar wording. Verify the displayed metric, source, filters and excluded rows before acting. Private filter values must be supplied again for a filtered follow-up. Phase 7 covers operational diagnostics and business impact.

## Phase 7 — Operations and business impact

The signed-in workspace now opens on Overview. Added scoped health and workload metrics, version comparisons, a CSV quality export, a decimal-based INR scenario calculator and a simulated ERP feed. Operations shows tenant-scoped stage diagnostics, recovery guidance, audit history, benchmark summaries and settings. See the [walkthrough and measurement rules](docs/operations.md).

Migration 007 records stage outcomes separately from business transactions. The first retry test showed that a simulated file used its upload ID in some diagnostics. The source is now identified as synthetic before computing the ID. An expanded desktop run exposed a timing issue where an in-flight quality check could return a reviewer to Overview after they chose Issues. The tab reset now happens when a check starts. The regression test holds back the check response while the user selects Issues.

### Verification

- Ran python -m pytest -q -s --tb=short against disposable PostgreSQL databases. All 52 tests passed in the final backend run. The 70-question offline analytics benchmark remained green. Tests verify that failing after the first 400 rows rolls back the import, retrying stores all 401 rows once and a duplicate attempt cannot create a second version.
- Tested simultaneous ERP imports, cross-organisation overview and diagnostic boundaries, CSV export, role checks, quality history, benchmark inputs, model fallback and workflow recovery. The estimate test reproduces 250 hours and INR 75,000 gross for 10,000 reviews and includes a negative case.
- Ruff checks, Python formatting, pip check and Prettier passed. Docker Compose built the API and web images. Vite removed two dependency annotations during bundling.
- Ran scripts/test-browser.ps1 on an isolated Compose project after rebuilding. All 18 Playwright tests passed in 43.2 seconds across desktop and mobile. They include the delayed response regression, negative estimate, simulated outage and replay, CSV download, selected dataset and chart/table controls.

### Limitations and next step

The connector is simulated. Handling metrics show elapsed time including waiting because active labour time is unavailable. Estimated savings depend on user assumptions. Diagnostics are best effort during a database outage. Evaluation panels require locally generated benchmark files. Phase 8 covers release verification.

## Phase 8 | Release verification

### Delivered

- Fixed the offline planner so "Which sources have unresolved duplicates?" groups candidate counts by system. Verified the expected source, value and Top five follow-up against a small independent fixture.
- Added a local steward demo that submits three clearly named synthetic catalogues through the API. The browser test repeats preparation, exercises pending and empty screens, finds the price outlier and missing value, approves a correction, checks revision 2 and audit history, then inspects query output and a chart.
- Added an opt-in, clearly labelled Phase 4 matching reference for the Compose demo. Local evaluation files take priority. No model, downloaded labels, raw data or account secrets are shipped.
- Added a GitHub Actions workflow, locked frontend linter, deployment guide, architecture and data model, benchmark context, screenshots, two timed demo scripts, 25 interview questions with answers and five evidence-based resume bullets.

### Local verification

- From backend with the project Python 3.12 environment, ran ruff check . ../scripts/prepare_demo.py and ruff format --check . ../scripts/prepare_demo.py. Passed after sorting imports and formatting the demo helper.
- Ran python -u -m pytest -q --tb=short -s with local samples, embeddings and ranker on a disposable database. 53 passed in 594.82 seconds. The full catalogue comparison produced 21,620 pairs and included the public EZXS88W link. The offline question suite recorded 70 cases, supported accuracy 100%, median 90.61 ms and p95 221.22 ms on this machine. No paid inference was used.
- Repeated python -m pytest -q -rs --tb=short in a clean local clone with the existing Python environment and a fresh test database. 43 passed, 10 sample-dependent tests skipped. After adding a reference-report test, python -m pytest -q tests/test_operations.py passed all 3 tests including that new case. The full and targeted runs together cover 54 distinct passing tests.
- Ran npm ci in the clean frontend, npm run lint, npm run typecheck and npm run build. The build succeeded with Zod annotation warnings and a chunk just above 500 kB. Verified docker compose build api web. The first scripts/test-browser.ps1 run passed all 20 Chromium cases in 2.7 minutes on isolated storage. Inspected the dashboard and SQL screenshots at desktop and mobile sizes. Verified local Markdown links.
- A clean local clone with generated development settings and no downloaded data or model built both images and passed all 20 browser tests in 52.8 seconds, including the additional side-by-side MX20 supplier price assertion. Screenshot inspection revealed a plural label for single pairs. Added a singular-label regression check. The final clean build passed frontend lint, type checks, production bundling and all 20 Playwright tests in 47.6 seconds. Rechecked both screenshots.

### Limits and next step

The clean environment reuses installed Python and Chromium tools. The public-data benchmark was not retrained. The dashboard identifies the bundled Phase 4 report. The ERP remains simulated, offline tests used the default local planner, and no external inference, production deployment or live cost validation was performed. Next, evaluate conflicting model identifiers on a new held-out sample. See [release notes](docs/release.md) and [demo scripts](docs/demo.md).

## Phase 10 | Dashboard and navigation

- Added a health gauge, scored dataset coverage and review counts. Single-source quality links retain the selected version. Unavailable scores remain distinct from zero. Date validation runs before a query. Reset filters clears the selection.
- Added a list-only filter for unscanned imports, section shortcuts, source score bars and compact source cards. Grouped desktop navigation, a mobile menu and a keyboard skip link are shared across screens.
- Preserved the existing API, score formula, tenant checks and approval workflow. The selection scopes dashboard totals and the CSV. The matching and approval links open their respective queues.
- Restored the pinned public catalogue and shipment files with python scripts/download_data.py --cache ../work and regenerated 802 labelled synthetic faults with python scripts/seed_demo.py. Ruff lint and format checks passed. On isolated PostgreSQL, python -u -m pytest -q -rs --tb=short passed all 54 tests in 823.79 seconds.
- Ran npm run lint, npm run typecheck, docker compose build api web and scripts/test-browser.ps1. Reviewed desktop and mobile screenshots. The first 22 browser cases passed, but a full-page mobile capture revealed that the offscreen skip link could cover a metric. Switched to clipping until focus and added keyboard regression checks.
- After the keyboard fix, lint, type checking and the production build passed again. All 22 Playwright tests passed in 1.2 minutes, including width checks at 320, 390, 768, 1024 and 1280 pixels. Captured the synthetic demo at 1440 × 900 and 390 × 844 after scanning only Depot. The overview correctly reported 1 of 3 datasets scored, 16 records, 15 candidate pairs and 2 active issues.

### Limits and next step

Chromium viewport tests do not cover every browser or physical phone. Vite reported a 506.89 kB minified JavaScript chunk (160.96 kB gzip). Profile screen loading before introducing code splitting. The previews use synthetic data and the matching queue still requires a human decision.

## Phase 11 | Personal hosting

- Added a single hosted image, a free Render Blueprint and a [Neon setup guide](docs/hosting.md). Production startup supports a named database owner, provisions one personal administrator on an empty database and checks the restricted roles. Setup secrets are removed from the serving process. Local demo files, credentials and model assets stay outside the build.
- In the project environment, ruff check and ruff format --check passed. The 54 existing backend cases passed in 237.16 seconds with local samples and the new hosted configuration test passed separately. Ran npm run lint, npm run typecheck, docker compose build api web and scripts/test-browser.ps1. All 22 Playwright cases passed in 3 minutes.
- Ran python deploy/verify.py against disposable pgvector PostgreSQL 16 and a 512 MiB web container. Verified SPA deep links, private login, cookie flags, unauthenticated access, CSRF rejection, simulated import, read-only question, logout, sign-in limits and restart without setup passwords. Added this test to CI.
- Published fe6cc31 to a single Render Free service backed by Neon. Verified the database connection with TLS certificate checking. Started with an empty personal workspace and kept the demo records local.
- Cleared the four provisioning values on Render and redeployed the same image revision. Before and after redeployment, Chromium verified HTTPS, health, anonymous access rejection, administrator login, Overview, a read-only Total products query, mobile width and logout. The live test did not import any data or measure sustained load. Automatic deploys remain off.
