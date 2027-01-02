# SupplyGuard AI

A purchasing team receives catalogues from different systems. One motor has no price. Another appears under two part numbers. SupplyGuard helps a steward compare the records, document a correction and check the result. Analysts can ask questions in plain English and inspect the read-only SQL behind each answer.

[Demo scripts](docs/demo.md) | [Release checks and deployment](docs/release.md) | [Interview guide](docs/interview.md)

![Desktop dashboard showing the synthetic motor catalogues](docs/images/overview.png)

The [dashboard guide](docs/operations.md) explains score coverage, missing scans and review queues. On a phone, open **Menu** for all destinations. [View the mobile overview](docs/images/overview-mobile.png).

## Host a personal instance

Follow the [Render and Neon setup guide](docs/hosting.md) for an independent, login-protected deployment. Use the [root Dockerfile](Dockerfile) for the hosted application and the existing Compose stack for local development. The [Render Blueprint](render.yaml) selects free compute and manual deployment. Local account passwords are never needed online.

## Run locally

With Python and Docker Compose installed, use PowerShell at the repository root.

```powershell
.\scripts\start.ps1 -Seed
python scripts/prepare_demo.py
```

The optional second command creates three labelled synthetic product catalogues and two comparisons. Sign in as the steward to [walk through the example](docs/demo.md).

Open [SupplyGuard](http://127.0.0.1:5180) or [API documentation](http://127.0.0.1:8018/docs). Find the generated DEMO_PASSWORD in your local .env file. The seed command is development-only and preserves existing accounts.

| Demo email | Organisation | Permissions |
| --- | --- | --- |
| admin@north.example.com | Northstar Supply | View members and register sources |
| steward@north.example.com | Northstar Supply | Register and view sources |
| analyst@north.example.com | Northstar Supply | View sources |
| admin@west.example.com | Westline Logistics | Manage a separate source directory and view members |

Try registering a Products source as the Northstar steward, then sign in as the Northstar analyst. The analyst sees the source without a write control. The Westline administrator sees a separate directory. All demo accounts share the local development password. Use this setup only on a local machine.

## Inspect operations

Open **Overview** to filter by dataset and upload dates, run checks, compare versions and export a quality report. **Operations** includes a simulated ERP outage and safe retry, recent pipeline stages, audit history, evaluation results and current limits. Follow the [five-minute demo](docs/operations.md) to reproduce the import and savings calculation. Benchmark files are optional and stay outside Git.

## Import a dataset

Register a source and open **Datasets → Import dataset**. Choose a file, review the suggested columns and confirm the import. The review page keeps original values alongside normalised rows, rejection reasons and version history.

The optional scripts below prepare the public Abt-Buy and SCMS files and deterministic synthetic fixtures. Run them from the repository root and reopen the import wizard. Select a Products source for Abt or Buy, or a Shipments source for SCMS.

```powershell
python scripts/download_data.py
python scripts/seed_demo.py
```

See the [walkthrough and API guide](docs/ingestion.md) for an example CSV, supported formats, file limits, offline setup and the storage model.

## Check data quality

Open **Data quality**, select a dataset version and choose **Run checks** as an admin or steward. Select a dimension to trace failures to original records. Analysts can inspect saved results. The [quality guide](docs/quality.md) includes a worked score, settings, API endpoints and measured synthetic anomaly results.

## Architecture

```mermaid
flowchart LR
  F[CSV or workbook] --> I[Preview and map]
  E[Simulated ERP] --> I
  I --> V[(PostgreSQL versions)]
  V --> Q[Rules and anomalies]
  V --> M[Candidate ranking]
  Q --> R[Investigation]
  M --> R
  R --> H{Human review}
  H -->|Approve| A[New revision and audit]
  H -->|Reject or defer| D[Saved decision]
  A --> V
  V --> B[Health dashboard]
  V --> W[Scoped analytics views]
  U[Question] --> P[Validated plan] --> S[Read-only SQL]
  S --> W --> C[Table and chart]
```

React and TypeScript run behind nginx with a same-origin FastAPI API. SQLAlchemy uses a restricted PostgreSQL role. Alembic creates the domain schema, pgvector extension and row policies. Passwords use Argon2id. Sessions use HttpOnly cookies, expiring server-side records and CSRF tokens. No external AI credentials are required.

- [Setup, tests and troubleshooting](docs/development.md)
- [Entity relationships and access boundaries](docs/database-schema.md)
- [Roadmap](ROADMAP.md) and [verified checks](PROGRESS.md)

## Compare products

Open **Product matching**, select two Products datasets of the same origin and choose **Find matches**. Expand a candidate to compare identifiers, capacities, prices and descriptions. Review decisions are saved without modifying the source records.

See the [matching guide and results](docs/matching.md) for offline MiniLM setup, the held-out Abt–Buy benchmark and the synthetic fault report.

## Investigate and approve

Choose **Investigate issue** from a quality issue or **Open investigation** from an expanded product pair. Use **Approvals** to return to a saved case. Reviewers can edit proposals, request another review, reject, defer, approve or reverse a change. A product merge requires a human decision. The original upload stays available.

The [investigation guide](docs/approvals.md) includes a sample CSV, a correction and reversal walkthrough, API routes and optional local Ollama setup.

## Ask the SQL copilot

Sign in and open **SQL copilot**. Try **Missing price rate by system** after importing Products, or **Late delivery rate by vendor** after importing Shipments. Inspect the SQL, source and excluded rows. See the [analytics guide](docs/analytics.md) for supported questions, privacy boundaries and evaluation steps.

## Evaluation

| Task | Data | Measures |
| --- | --- | --- |
| Product matching | [Abt-Buy](https://pubs.dbs.uni-leipzig.de/research/projects/benchmark-datasets-for-entity-resolution) | Recall at K, precision, recall and F1 on held-out groups |
| Shipment analytics | [Historical shipment lines](https://github.com/MSadriAghdam/Supply-Chain-Prediction_Neural-Network-ML/blob/main/SCMS_Delivery_History_Dataset.csv) | Result accuracy against independent SQL references |
| Remediation | Labelled synthetic errors | Detection accuracy, review volume and reversibility |

The [held-out matching study](docs/matching.md) found 220 of 220 links within five hybrid suggestions. The forest scored 87.44% end-to-end F1. Review remains mandatory. The [release report](docs/release.md) separates public catalogue results, synthetic fault checks and the offline question suite.

[Desktop SQL example](docs/images/copilot.png) | [Mobile SQL example](docs/images/mobile.png)

## License

[MIT](LICENSE)
