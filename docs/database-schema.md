# Data model through migration 007

Alembic revision 001 creates the identity, operational and evaluation tables. Revision 002 enables versioned intake. It adds origin to datasets, mapping and provenance metadata to dataset versions and error and warning arrays to raw records. The application can append but cannot update or delete these records. See [the ingestion guide](ingestion.md) for the import transaction.

```mermaid
erDiagram
  USERS ||--o{ ORGANISATION_MEMBERSHIPS : joins
  ORGANISATIONS ||--o{ ORGANISATION_MEMBERSHIPS : grants
  ORGANISATION_MEMBERSHIPS ||--o{ SESSIONS : authenticates
  ORGANISATIONS ||--o{ PIPELINE_EVENTS : monitors
  ORGANISATIONS ||--o{ DATA_SOURCES : owns
  DATA_SOURCES ||--o{ DATASETS : supplies
  DATASETS ||--o{ DATASET_VERSIONS : versions
  DATASET_VERSIONS ||--o| INGESTION_JOBS : tracks
  DATASET_VERSIONS ||--o{ RAW_RECORDS : preserves
  RAW_RECORDS ||--o{ RECORD_VERSIONS : revises
  RAW_RECORDS ||--o{ PRODUCTS : identifies
  PRODUCTS ||--o{ PRODUCT_EMBEDDINGS : represents
  PRODUCTS ||--o{ INVENTORY : stocks
  WAREHOUSES ||--o{ INVENTORY : holds
  RAW_RECORDS ||--o{ SUPPLIERS : describes
  SUPPLIERS ||--o{ PURCHASE_ORDERS : receives
  PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_LINES : includes
  PRODUCTS ||--o{ PURCHASE_ORDER_LINES : references
  RAW_RECORDS ||--o{ SHIPMENT_LINES : preserves
  DATASET_VERSIONS ||--o{ PROFILING_RESULTS : measures
  DATASET_VERSIONS ||--o{ QUALITY_RUNS : evaluates
  QUALITY_RUNS ||--o{ QUALITY_ISSUES : detects
  QUALITY_RULES ||--o{ QUALITY_ISSUES : checks
  QUALITY_ISSUES ||--o{ ANOMALY_RESULTS : explains
  RAW_RECORDS ||--o{ DUPLICATE_CANDIDATES : compares
  PRODUCTS ||--o{ DUPLICATE_CLUSTERS : canonical
  RAW_RECORDS ||--o{ DUPLICATE_CLUSTERS : member
  QUALITY_ISSUES ||--o{ INVESTIGATION_RUNS : investigates
  INVESTIGATION_RUNS ||--o{ INVESTIGATION_STEPS : executes
  INVESTIGATION_RUNS ||--o{ REMEDIATION_PROPOSALS : proposes
  RECORD_VERSIONS ||--o{ REMEDIATION_PROPOSALS : baseline
  REMEDIATION_PROPOSALS ||--o| APPROVAL_DECISIONS : resolves
  ORGANISATION_MEMBERSHIPS ||--o{ APPROVAL_DECISIONS : reviews
  ORGANISATION_MEMBERSHIPS ||--o{ AUDIT_EVENTS : records
  ORGANISATION_MEMBERSHIPS ||--o{ ANALYTICS_CONVERSATIONS : owns
  ANALYTICS_CONVERSATIONS ||--o{ ANALYTICS_MESSAGES : contains
  ANALYTICS_MESSAGES ||--o{ ANALYTICS_QUERY_RUNS : executes
  MODEL_VERSIONS ||--o{ EVALUATION_RUNS : benchmarks
  EVALUATION_RUNS ||--o{ EVALUATION_METRICS : measures
```

## Isolation and traceability

Each domain foreign key includes the organisation ID. PostgreSQL row policies use a transaction-local sg.org value derived from the authenticated membership. Without that setting, domain reads through sg_app return no rows. The API scopes identity queries separately because it must look up a session before knowing its organisation. Only admins can list their organisation's members.

The app role can create sources and append related audit events in one transaction. It cannot modify raw records. The compound key on organisation, source and versioned source rows supports tracing a corrected payload back to its original. Tests insert the fixture through the migration role. The approval queue records reviewer decisions and preserves the original payload.

The migration role owns schema changes. The sg_reader role defaults to read-only transactions and has no application table grants. Migration 006 supplies curated analytics views. Use the supplied dedicated PostgreSQL cluster because role names are cluster-wide. Future migrations should add field-level constraints, lineage and indexes as each workflow is implemented.
