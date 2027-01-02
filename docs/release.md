# Release guide

## Local deployment

Use a dedicated development machine with Docker Compose v2 and Python 3.12. Initial image builds and package installation need internet access. The normal demo runs locally with the default offline planner and rule-based explanations. The [setup guide](development.md) covers native tools, migrations and startup problems.

```powershell
git clone https://github.com/nikhilpatwardhan21/supplyguard-ai.git
Set-Location supplyguard-ai
.\scripts\start.ps1 -Seed
python scripts/prepare_demo.py
docker compose ps
```

The expected services are db, api and web. The migration job exits after revision 007. Visit [the dashboard](http://127.0.0.1:5180) and [API docs](http://127.0.0.1:8018/docs). Follow the [steward walkthrough](demo.md). If startup fails, inspect `docker compose logs --tail 60 migrate api web` and check ports 5458, 8018 and 5180. Use `docker compose down` to stop. Preserve the volume and its original .env credentials.

### Moving beyond a local demo

See the [personal hosting guide](hosting.md) for Phase 11 setup and limitations.

1. Build immutable web and API images from the same reviewed commit. Configure a dedicated PostgreSQL 16 cluster with pgvector. Keep database and API ports private and expose only the same-origin web proxy behind HTTPS.
2. Provision secrets through the hosting environment. Disable demo seeding and DEMO_REFERENCE. Verify secure cookies, session expiry, proxy settings, CSRF protection and role boundaries with test accounts. Review infrastructure access to uploads, logs and shared reports.
3. Back up the database and test restoring it. Run migrations with the migration principal before starting the restricted application. Mount only approved samples, weights and aggregate reports read-only.
4. Smoke-test login, a test import, isolation and read-only queries. Monitor health, error rates, query latency and disk growth. Retain the previous compatible image and a tested restore point. Validate rollback on staging before changing the live schema.

This is a deployment checklist. Public hosting, live ERP integration, load testing and production security review remain open.

## Repeat the release checks

Use the [development setup](development.md) for Python 3.12, the locked virtual environment, Node 24 and the local Compose database. Run the following in PowerShell from the repository root. Use a fresh terminal for browser checks so development port overrides are absent.

```powershell
. ./scripts/native.ps1
Set-Location backend
ruff check . ../scripts/prepare_demo.py
ruff format --check . ../scripts/prepare_demo.py
python -m pytest -q -rs
Set-Location ../frontend
npm.cmd ci
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npx.cmd playwright install chromium
Set-Location ..
```

```powershell
. ./dev.ps1
docker compose build api web
./scripts/test-browser.ps1
```

Pytest creates and drops a uniquely named database on the local development cluster. The browser script starts a disposable Compose project on 5459, 8019 and 5181. Run one browser suite at a time. The tests exercise Chromium at 1440 × 900 and 390 × 844. Mobile layout uses a narrow viewport. Real phones and other engines remain untested. Biome checks unused imports and variables, unreachable code and duplicate object keys. Prettier checks formatting.

The [Actions workflow](../.github/workflows/verify.yml) runs the clean checks on push and pull request. External datasets and weights are optional. For full coverage prepare [catalogues and local embeddings](matching.md), the SCMS shipment sample and the seeded files before pytest. See the [verification log](../PROGRESS.md) for executed runs.

## Evidence and provenance

| Source | Observation | Interpretation |
| --- | --- | --- |
| Public Abt–Buy benchmark, Phase 4 | Hybrid retrieved 200/220 at rank one and 220/220 within five. Forest F1 87.44%, logistic F1 85.71%, heuristic F1 82.23%. | Retrieval passed the recall goal. Classification missed the 90% F1 target. Suggestions need review. |
| Public Abt–Buy integration test | 1,081 Abt and 1,092 Buy products, 20 suggestions per source row | 21,620 candidate pairs are a review pool. The known EZXS88W link is checked separately. |
| Seeded product faults | 30 of 37 injected price spikes flagged, 7 missed | 81.08% recall on this synthetic task. Real-world anomaly precision is unknown. |
| Offline question suite | 70 cases, 100% supported answer accuracy in the recorded run | Includes clarification, denial and unavailable cases. This finite question set cannot establish accuracy on arbitrary English. |
| Historical SCMS import | 10,324 accepted lines and 4,126 warnings in the full run | Warnings require interpretation before using delivery metrics. |

[Abt–Buy](https://pubs.dbs.uni-leipzig.de/research/projects/benchmark-datasets-for-entity-resolution) supplies public catalogue records and reference links. [SCMS](https://github.com/MSadriAghdam/Supply-Chain-Prediction_Neural-Network-ML/blob/main/SCMS_Delivery_History_Dataset.csv) supplies shipment lines. [The downloader](../scripts/download_data.py) identifies the inputs. Keep labels outside the serving container. [Seeded faults](../scripts/seed_demo.py), [fictional motors](../scripts/prepare_demo.py) and the simulated ERP feed are separate synthetic sources. No measured financial benefit is claimed.

The Compose demo uses [aggregate Phase 4 results](../backend/app/matching_reference.json) when no local results.json exists. Operations marks these as a reference. The timestamp comes from the original report file. Running the [matching evaluation](matching.md) produces local results that take priority. A clean installation uses lexical matching until the optional model is installed. The displayed benchmark measures the earlier model experiment.

### Reading the screenshots

The [overview](images/overview.png) shows three synthetic motor catalogues. Only Depot has been scanned, so the score represents one dataset. Two issues remain. The [desktop](images/copilot.png) and [mobile](images/mobile.png) captures include synthetic sources from the browser suite. Mobile runs second in the same temporary organisation, so its chart includes both sets. In the motor example all fourteen Depot rows have one supplier candidate. Only MX20 is the intentional match. The other thirteen are useful examples of why candidate counts overstate the number of confirmed duplicates.

### Next improvement

Test model-number conflict handling on a new held-out sample and measure false positives at fixed recall. Collect steward decisions on uncertain pairs before considering any automation. Profile the largest frontend bundle and split heavy screens if startup time warrants it.
