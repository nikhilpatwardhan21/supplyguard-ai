# SupplyGuard AI engineering instructions

Read README.md, ROADMAP.md and PROGRESS.md before starting work. Check the working tree and preserve existing edits. Work on the requested phase only. Commit, push or deploy only when authorised.

## Implementation

- Use Python 3.12 and a project-local virtual environment. On this machine run .\dev.ps1 in PowerShell for the project Python and Node versions. Use uv python find 3.12 to locate the base interpreter. Keep dependencies and lockfiles reproducible.
- Prefer a modular FastAPI backend and React TypeScript frontend. Keep business calculations in testable services. Use migrations for database changes.
- Preserve raw inputs. Apply validated changes through an authorised service after human approval. Keep version history and ensure retries are idempotent.
- Treat uploaded records as untrusted. Enforce organisation boundaries independently of model output. Limit analytics to authorised views, parameterised filters and a read-only database role.
- Default to offline operation. Keep secrets, uploads, model binaries and raw datasets outside Git. Require explicit configuration for external inference.

## Verification

Run relevant tests and builds after each change. Record commands, results, limitations and next steps in PROGRESS.md. Keep metrics reproducible, separate synthetic data from real data and never report unexecuted tests as passing. Test access boundaries, approval retries and independently verified query results.
