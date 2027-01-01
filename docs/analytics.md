# SQL copilot · Phase 6

Run the normal startup command in the README to rebuild and migrate. Sign in as an analyst, steward or admin, then choose **SQL copilot**. Import the sample SCMS.csv as Shipments first for the vendor example. Confirm the ASN/DN column maps to shipment_id and check scheduled and delivered dates. The app always uses your current organisation.

## Walkthrough

1. Ask **Which vendors have at least 20 shipments and more than 15% late deliveries?** Check the eligible, excluded_dates and late columns. The minimum includes 20 and the rate must strictly exceed 15%. Both constraints apply after grouping.
2. Try **Freight by country**. Expand the SQL panel to inspect the source, bound parameters and limit. Exported CSV uses unrounded fractions and blank nulls. Text that looks like a spreadsheet formula is escaped.
3. Try **Monthly spend in 2024** on purchase orders, then **previous period**. A full year or month shifts by one calendar period. Other ranges shift by the same number of days. The displayed end parameter is exclusive.
4. Ask **Shipment count by vendor**, then **break that down by country**, then **top five**. This changes the grouping and retains the measure. Ranking ties use ascending dimensions, with missing labels last. A new metric starts a fresh plan.
5. Try **Missing price rate by manufacturer** or **Unresolved duplicates by system**. A system means the registered data source. Supplier issues refer to the Suppliers domain. Use quoted filters such as `country="India"` or `dataset="Catalogue"`. Missing filters include every eligible dataset.

This is an offline keyword planner with a controlled vocabulary. Ask about one measure with one grouping at a time. Currency grouping is automatic. Review the interpreted measure and SQL before using an answer. Rephrase unsupported wording. No LLM or external service processes questions. A rating is stored with the answer and does not train a model.

## Glossary and scope

The versioned [glossary](../backend/app/glossary.py) maps each measure to its expression, domain, units, dimensions and limitations. Authenticated users can search `GET /api/v1/analytics/glossary?q=freight`. The only public analytics operations are glossary, history, question and rating. No endpoint accepts SQL or a caller-supplied plan.

| View | Grain and interpretation |
| --- | --- |
| product_quality | Latest accepted revision of each accepted row on the newest version of each product dataset. Distinct SKU counts use exact text. |
| quality_issue_summary | Latest scan of the newest version per dataset. Open counts exclude final decisions. Affected inventory counts an inventory row with a finding once even with several findings. Match exactly one current product by SKU and equal, known unit. Use non-negative quantity and price with a known currency. This is exposure, never savings. |
| supplier_performance | One row per grouped shipment. Month refers to scheduled date. Delay in days is final delivery minus scheduled date. Early deliveries add zero to average days late. |
| shipment_summary | Same groups, with freight. A line without an ID forms an excluded group of its own. |
| procurement_spend | One accepted order line. Month refers to order date. Totals use known amounts only, in original currencies. |
| remediation_history | One candidate pair per model on current imports or one issue investigation across versions. Pair source comes from the matching evidence. The open-investigation fraction is a proxy for manual review. Resolution hours run from creation to last update of a resolved investigation. Approved corrections exclude reversed cases. Dates refer to creation. |
| dataset_health | Latest scan per version. Mean scores weight versions equally. A change is the difference between consecutive scans when an approval for that version occurred in between. Other edits may also contribute. |

Except for the historical metrics above, the scope is the latest import per dataset. Importing overlapping data into separate datasets may count it twice. Filter by dataset when needed. Rejected rows have no accepted revision. Null grouping labels remain visible. Counts of no rows are zero. Missing sums, averages and undefined rates remain null. Empty grouped results do not imply zero. Ranking charts show at most ten groups. Monthly trends use dated values in order. Monetary series can be charted when they share a currency.

## Shipment assumptions

A profile of the local public SCMS sample found 10,324 lines and 7,030 vendor plus ASN/DN groups. Of these, 1,450 have multiple lines and 10 have conflicting scheduled date strings. The identifier is a working assumption. Confirm it with the data owner before operational use.

Group within dataset version and vendor using the source shipment ID. Require one common non-null scheduled date and all actual delivery dates. Compare the last delivery to the schedule. A schedule may have been revised. No original-promise history is available. Missing IDs, incomplete dates and inconsistent schedules cannot contribute to rates. Country, mode or product group stays null if inconsistent or incomplete. A scheduled-date filter also removes undated groups before counts. If a threshold removes all groups, inspect the unfiltered eligible and excluded counts first.

An identified shipment contributes at most one distinct known freight charge with a known currency. Repeated identical charges count once. Text references to other lines remain unavailable. Multiple distinct charges are ambiguous and excluded. Late value requires all line values and a consistent known line currency. USD in a freight heading does not establish a currency for line amounts. No currency conversion or cross-dataset product-to-shipment inference is performed.

## Access and verification

The API rechecks the session, membership and CSRF token for each question. Plans whitelist identifiers and bind values. SQLGlot checks the final single SELECT. The independent sg_reader login receives SELECT on seven security-barrier views. A database function resolves a live session digest to a workspace. Setting an organisation ID alone grants no data. The internal current_rows projection and base tables are inaccessible. Read-only transactions cap statement time at 15 seconds and rows at 100 or lower configured limits. The app role saves only typed context, with quoted values redacted and no original prompts, returned rows or SQL parameters. Restate filters for a filtered follow-up. History and feedback are scoped to the signed-in membership.

For development, run from the repository root against the local PostgreSQL service.

```powershell
. ./scripts/native.ps1
Set-Location backend
python -m pytest -q -s tests/test_analytics.py
```

The fixture uses an isolated organisation in a disposable database. Independent SQL over hand-grouped synthetic inputs checks ordered group labels and measures at six decimal places, ISO dates and exact nulls. Tests separately verify counts, cross-organisation access, disallowed SQL, invalid plans, history, feedback and the reader grants. Reports in artifacts/evaluation/copilot.json and copilot.csv include every example and failed answers. Timing includes local HTTP test-client overhead. The held-out split tests wording on the same synthetic data. It does not measure accuracy on arbitrary production questions.
