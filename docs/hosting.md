# Personal hosting on Render and Neon

Use [Render Free](https://render.com/docs/free) for one web service and a separate [Neon Free](https://neon.com/docs/introduction/plans) project for PostgreSQL. This is a small personal installation. The web address is public. Only authenticated users can access business records. The local Compose project, accounts and volumes stay independent.

```mermaid
flowchart LR
  B[Browser] -->|HTTPS| R[Render web service]
  R --> U[React assets]
  R --> A[FastAPI]
  A -->|sg_app over TLS| P[(Neon PostgreSQL with vector)]
  A -->|sg_reader over TLS| V[Scoped analytics views]
  V --> P
```

## Prepare a dedicated database

1. Create an empty Neon Free project with PostgreSQL 16. Choose the closest available region to the web service. Keep this database dedicated to SupplyGuard. Setup creates database roles, installs vector and runs all migrations.
2. In the Connect dialog choose a **direct** connection with pooling disabled. Save the hostname, database, owner role and password in a password manager. The owner is often named neondb_owner. The application expects port 5432.
3. Decide which private email will be the first administrator. Generate a unique password of 20–256 characters. Keep this in a password manager. The hosted image does not use the local seed script or demo credentials.

## Deploy one web service

Use the repository [Render Blueprint](../render.yaml) on a new service, or configure the same variables manually on an existing one. The [root Dockerfile](../Dockerfile) builds React, then packages the compiled assets with Python 3.12. Use the repository root, branch main, Docker runtime, Free instance, manual deployments, and /ready for the Render health check. Review the plan and workspace quotas before confirming. No persistent disk, worker or Render database is required.

| Render variable | Value |
| --- | --- |
| DB_HOST, PGDATABASE | Direct Neon host without a scheme or path, and the database name |
| PGSSLMODE, PGSSLROOTCERT | verify-full and /etc/ssl/certs/ca-certificates.crt |
| APP_PASSWORD, ANALYTICS_PASSWORD, SESSION_SECRET | Three separate random values of at least 32 characters. The Blueprint generates them. Retain these on redeploy. |
| DB_OWNER, POSTGRES_PASSWORD | Neon owner and its password for initial setup or migrations only |
| INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_PASSWORD | Private personal login for an empty database only |
| MAX_UPLOAD_SIZE_MB | Start at 10 for the small instance. Prefer short practice files. |

The initial process verifies the configuration, migrates the schema, creates one administrator if no users exist and checks the restricted application and read-only connections. The serving process starts with the owner and provisioning variables removed from its environment. **After first login remove the four setup variables from the Render service settings and redeploy.** Confirm the same account still works. If a future release includes migrations, supply the owner settings for that deployment and remove them again. Changing the initial password variable will not reset an existing account. Changing application database role passwords requires coordinated rotation in PostgreSQL.

## Check the release

- Expect the sign-in form at the root URL and on a direct visit to /operations. Unauthenticated /api/v1/auth/me should return 401. /ready checks that the service has started. /api/v1/health checks the live database.
- Sign in over HTTPS. Open Operations and import the synthetic ERP sample, then run checks. Ask “Total products” in SQL copilot. A new workspace with only this sample has three products. Sign out and reload.
- Locally, install the frontend dependencies with npm ci in frontend and install Playwright Chromium. From the root run `python deploy/verify.py` with Docker running. This creates a uniquely named temporary stack with a 512 MiB web limit, tests auth, CSRF, the reader and a restart without setup secrets, then removes that stack. It uses an isolated local database without cloud credentials. GitHub Actions runs the same smoke test.

## Cost and recovery

Free web instances can sleep. Allow time for a cold start. Free instance hours, builds and bandwidth are shared across the Render workspace. Keep spend controls in place and check both provider dashboards before increasing usage. No scheduled keep-alive is required. Hosting limits and available plans can change.

Upgrade the existing web service first for more memory or always-on access. Upgrade Neon separately if more database capacity or retention is needed. Keeping the same database, application secrets and service avoids a data transfer. If moving to another provider, take a backup and test restoring it to a separate cluster with the required roles and extension before switching traffic.

The built-in sign-in limit is 12 requests per minute for one process. It resets on restart and can temporarily block the owner after repeated failures. The local ONNX model and external LLM services are excluded. Start with synthetic data. Large comparisons, concurrent workloads, disaster recovery and real-device testing require additional validation before broader use.
