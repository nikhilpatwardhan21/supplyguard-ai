# Investigations and approvals

Phase 5 adds a review queue for quality issues and product pairs. Admins and stewards can gather evidence, save proposals and decide cases in their organisation. Analysts can read the queue and evidence. Original uploads remain unchanged.

## Try a correction

1. Import the following CSV as Products and run its quality checks.

```csv
sku,name,price,currency
A,Motor,,USD
B,Pump,10,USD
```

2. In **Data quality → Issues**, expand the missing price and select **Investigate issue**. Review the source, observed value, expected value and evidence limitations. The application leaves the missing price blank.
3. For this example, assume a supplier invoice confirms 12 USD. Enter 12 under **Proposed price**, add a note and select **Save proposal**. Saving a draft leaves the dataset untouched.
4. Select **Defer**. Reopen **Approvals** or reload the browser. The edited proposal survives. **Request another review** requires a different authorised member to approve.
5. Select **Approve correction**. The outcome shows revision 2 and a refreshed score. Check **Datasets → Normalized values** and the accepted CSV export. The uploaded cells are still available in **Original values**.
6. **Reverse with new version** writes revision 3 using the values from before the correction. The earlier approval remains in the activity history.

Records rejected during import lack an accepted base revision. Investigate the error and repair the source file in a new import. The workflow does not create a business record from an invalid row.

## Review a product pair

Open a pair in **Product matching** and choose **Open investigation**. The existing status buttons support initial triage. Open the investigation to see the proposal and approval controls. The first catalogue supplies the initial canonical values. Blank values stay blank until a reviewer supplies evidence. Compare both SKUs, the product names, inferred model codes, descriptions, manufacturers and prices. Expand tool results for identifiers and prior decisions.

**Approve merge** requires acknowledgement of field conflicts. Approval creates a canonical product and links both original records. Each member retains its own SKU and source. Shared populated fields are written to new member revisions. An unpriced canonical entry can still link the original records. The typed products table stores a numeric price only when currency is known. The complete proposal and final record values remain in the workflow. A member can have only one active canonical link. Reversal deactivates those links and appends restored revisions. Use a new comparison after a correction. Old comparisons retain the record revisions used when scoring.

**Mark distinct** is available for pairs. **Reject** closes the proposal. Neither changes business values. **Defer** keeps the proposal in the queue. The decision history records notes and the identity of the acting reviewer.

![Side-by-side catalogue review in the demo workspace](approval.png)

## Execution and recovery

LangGraph routes a typed thread through evidence gathering, human review, decision and post-commit refresh. The application stores its own PostgreSQL checkpoints in investigation_runs. The thread UUID, next phase, version counter and JSON snapshot are durable. Steps live in investigation_steps. Each transition uses a separate transaction. No in-memory process state is needed to resume.

- **Gather** loads the source records, applicable rules, related IDs, duplicate candidates, supplier matches, comparable price statistics, previous corrections and field comparisons. Missing context is shown explicitly.
- **Review**, **Second review** and **Deferred** pause for a person. Each command supplies a fresh request UUID and the displayed epoch. The server checks both, locks the case and validates the actor and tenant. Replaying an identical request by the same actor cannot apply a second revision. Reusing its key with a different body returns a conflict.
- **Decision** rechecks the current import, record revisions, active canonical links and applicable report or matching evidence. The approval history, new versions, audit event and checkpoint commit together. Database locks time out after five seconds, statements after 45 seconds and operational errors receive at most one retry. Graph execution is bounded to five steps.
- **Refresh** runs only after the write commits. It computes quality reports over the current values using the saved mappings, while retaining the original upload date for freshness checks. A failed refresh leaves a recoverable checkpoint. Reopen the case and select **Resume investigation**. Reload the case after an interrupted response before attempting a new decision.
- **Approved**, **Rejected**, **Distinct** and **Reversed** preserve the outcome. A reversal requires the precise revisions created by the approval. A newer intervening change blocks reversal. Schema downgrade is not a business reversal and may require archiving incompatible history first.

The latest quality score reflects mapped fields only. A successful approval does not guarantee that unrelated checks pass. Comparisons and historical quality reports are snapshots. Reviewers must confirm factual accuracy and business context.

## Explanations

The default mode is **Rule-based summary**. To enable the optional local provider, configure OLLAMA_MODEL and an HTTP OLLAMA_BASE_URL for localhost, 127.0.0.1 or host.docker.internal. From Docker Desktop, use http://host.docker.internal:11434 for a host service. Recreate the API container after a configuration change. No model download or hosted API key is required for the default mode.

Only application rule names and canonical field names are sent to the local provider. It can suggest a hypothesis and a manual check. Pydantic validates the response, and an invalid or unavailable provider falls back to deterministic text. The model receives no source descriptions, credentials, mutation tools or authority to approve. The local provider was tested with simulated responses.

## API

Use the existing authenticated session and CSRF headers under /api/v1.

- POST /investigations with kind (issue or match) and id, or POST /investigations/{kind}/{subject_id}, starts or reopens the same subject.
- GET /approvals lists cases. GET /investigations/{id} and GET /investigations/{id}/steps return the saved snapshot and activity.
- POST /approvals/{id}/{action} accepts approve, modify, reject, request-review, defer, distinct or reverse. Supply epoch, request_id and optional notes. Only modify accepts a changes object. For conflicting pairs, include confirm_conflicts on approval.
- POST /approvals/{id}/resume continues a pending gather or refresh. An interrupted review remains paused until a valid decision arrives.
