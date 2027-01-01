# Operations and business impact

## Read the overview

Choose a dataset and UTC upload dates, or keep all datasets selected. Reset filters clears the entire selection. The score ring uses the mean of available scores from the latest imports in scope. Check the coverage below the heading before comparing scores. An unavailable score shows a dash. Zero represents a measured value.

The four review counts open the quality, matching and approval workspaces. With a single dataset in scope, the quality links include its selected version. Matching and approvals open their own queues. The upload dates apply to this dashboard.

In Source health, use **Show unscanned** to find imports without a quality run. This only filters the source list. The summary and CSV still represent the full selection. Use **Analyse** as a steward or admin and **Inspect** to open a saved report. After every dataset has a scan, the list automatically shows all sources.

On a phone, swipe the navigation strip or open **Menu** to see all destinations. Source rows become cards so actions remain visible. Keyboard users can tab to **Skip to content**. The dashboard section links jump to findings, versions, jobs and business impact.

## Five-minute walkthrough

1. Sign in as a steward. Overview shows the latest import per dataset in the selected UTC upload dates. Use **Data sources** to register a source or **Upload data** to import a file.
2. Open **Operations** and choose **Simulate outage**. Expand the failed ERP connector entry. No materials have been imported by that attempt. Choose **Retry import**, then **Import version 1** once more. The second successful call returns the original version.
3. In **Overview**, select **Simulated ERP - Materials** and choose **Analyse**. Use **Inspect** to review the missing motor price. The three synthetic products include a motor, an axle and a bearing.
4. Import version 2 from Operations. Analyse that version, compare the two rows under **Version comparison**, then export the CSV. The simulated supplier of the file filled in the price. No manual correction should be credited for this change.
5. In **Business impact**, change operating costs to INR 80,000. With the initial example workload and review times the net result becomes negative INR 5,000. Change the number of reviews or use the recorded count. Inputs are temporary.

## Metrics and evidence

| Display | Interpretation |
| --- | --- |
| Health | Unweighted mean of latest available scan scores across the selected current versions. Missing scores are omitted. |
| Records | Imported rows, including rejected rows. |
| Active issues | Latest scan findings without an approved, rejected or distinct decision. Severe anomalies are the High or Critical subset with a detection method. Supplier counts use available supplier labels or IDs. |
| Candidates | Model candidate pairs attributed to the source import. A pair can recur in another model run. An approved pair counts as confirmed. |
| Pending approvals | Review, second review and deferred investigations on the selected imports. A resolved issue on an earlier scan of the same version still counts in correction history. |
| Reviewed rows | Distinct source records with a match review event or an approved, rejected or distinct investigation. The target of a pair is not counted again. |
| Mean resolution | Elapsed minutes from investigation creation through last update for approved, rejected or distinct cases. Includes queue time. Active labour time is not instrumented and is never inferred from this measure. |
| Change | Difference in score points from the preceding import within the selection. A matching population fingerprint and equal settings enable the comparability flag. Review references and other edits before drawing causal conclusions. |
| Trends and reports | The 30 most recent saved scans show historical scores. The CSV includes version-level counts, dimensions, severities, score differences and comparability for the selected imports. Blank values indicate missing measurements. |

Use **Data quality** for profiles, missing fields, price quartiles and peer evidence. Check unit and currency before comparing prices. Product matching keeps the two records aligned. Open the investigation in Approvals for the tool evidence, proposal, validation result, reviewer notes and checkpoint history. Resume a paused investigation there.

The copilot dataset selector limits results to a unique dataset name validated inside the current organisation. For duplicate names, clear the selector and use a quoted system filter. A filtered question in recent history must be restated because private filter values are redacted. The chart switch appears for multiple comparable values. Monthly rows use an ordered line and rankings use bars. The table remains available. Mixed currencies stay in the table. Only bold and inline code are formatted in explanatory text. Raw HTML is escaped.

## Diagnostic records and retries

The API stores the last stages of each instrumented request in an append-only tenant-scoped table. The UI lists up to 150 recent stages and 80 audit events. Match retrieval and classification interleave, so their active durations partition the loop. Outer stages such as quality analysis include nested work. Do not sum overlapping spans. Upload counts files, retrieval counts source rows, classification counts pairs and SQL counts returned result rows. Completed stages do not establish that a later stage committed.

Diagnostic writes use a separate transaction after the request. The event payload excludes file contents, SQL filter values, credentials and exception text. A failed transaction can therefore leave diagnostic evidence while its business rows roll back. When PostgreSQL itself is offline, the UI shows a connection error and a retry control. The server can log a request ID but cannot persist a stage to an unreachable database. There is no background replay of failed writes.

- If schema detection fails, save a UTF-8 CSV or a single-sheet XLSX. Check that headers are unique. Map each required field to a different column.
- For rejected rows, export the rejected CSV, correct the values and upload a new version. Replaying an identical committed file returns a conflict in the ordinary uploader. A failed transaction can be retried with the original file.
- Restore local model files and compare again after an outage. Missing MiniLM assets allow a labelled lexical fallback. A small peer group needs more comparable values before statistical scoring.
- Reuse the same investigation command ID when retrying a decision. Refreshing an already completed step does not apply the same revision twice.

## Simulated ERP contract

The connector uses an in-process fixture. No SAP server, live customer records, credentials or remote write operations are involved. The registered source is **Simulated ERP / Materials**. Both revisions are labelled Synthetic. The second revision requires the first. A dataset-level transaction lock, stable identity and file checksum prevent duplicate versions on replay or concurrent requests.

| Input | SupplyGuard |
| --- | --- |
| MATNR | sku |
| MAKTX | name |
| STPRS | price |
| WAERS | currency |
| MEINS | unit |

## Estimate and benchmark scope

For one period, manual and assisted hours each equal the same record count multiplied by minutes per review and divided by 60. Multiply the unrounded difference by the hourly rate for gross labour value. Subtract incremental operating costs for the net estimate. The calculator uses decimal arithmetic and rounds displayed values. At 10,000 reviews, 2 versus 0.5 minutes, the difference is 250 hours. At INR 300 per hour that is INR 75,000 gross. No inventory value or duplicate count is treated as cash savings.

Evaluation reads the locally generated matching and synthetic copilot reports from the read-only evaluation mount. They are shared development benchmarks, independent of workspace records. A content fingerprint identifies the report version and the file modification time identifies when it was saved. Matching displays confusion counts, F1, Brier score and recall at 1, 5, 10 and 20. Copilot failures are benchmark questions only. Missing reports produce an empty state. Keep the evaluation directory limited to non-private benchmark outputs.
