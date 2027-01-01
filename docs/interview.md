# SupplyGuard AI interview guide

## Product and data

1. **Who uses this?** A data steward investigates inconsistent catalogue records. An analyst uses the resulting data to answer operational questions.
2. **Why do duplicates matter?** Purchasing may count one part twice or miss an existing supplier price. A suspected duplicate alone cannot prove financial loss.
3. **Does it connect to SAP?** The demonstration simulates a materials feed. Live credentials, field contracts and reconciliation with an ERP remain integration work.
4. **Why preview an upload?** A steward can correct field mappings and check the file identity before committing rows.
5. **What happens to malformed rows?** Intake retains the original values and records errors so reviewers can distinguish rejected records from accepted rows with warnings.
6. **How do retries work?** The importer recognises previously submitted content in its dataset scope. The demo repeats submission and compares returned dataset IDs.
7. **Why preserve versions?** A reviewer can identify the baseline, trace a correction to a decision and reverse it with another revision.

## Quality and matching

8. **What does health measure?** A weighted combination of applicable quality dimensions. Missing evidence can make a dimension unavailable. Inspect the counts behind any change.
9. **How do you compare prices?** Check currency, unit and comparable product context first. Mixed units can create a convincing false alarm.
10. **Is an outlier an error?** No. A bulk pack or a scarce spare may explain a high price. Check the source before proposing a change.
11. **Why retrieve before classifying?** Ranking twenty targets per Abt row reduces 1,180,452 possible comparisons to 21,620 pairs for detailed review.
12. **Why combine lexical and semantic similarity?** A model code may distinguish two otherwise identical descriptions. Embeddings can recover different wording for the same item.
13. **How did you prevent label leakage?** Split linked groups before fitting, use validation for thresholds and keep benchmark labels outside the serving container.
14. **What is recall at five?** The fraction of known links found within the first five suggestions. Hybrid retrieval found 220 of 220 on the held-out split.
15. **Why keep a human decision?** The forest missed 32 labelled links and suggested 22 false positives at its evaluated threshold. A high rank alone is insufficient.
16. **Which failure would you tackle first?** Examine incompatible model identifiers among false positives. Evaluate a conflict feature on a new held-out split before changing policy.

## Workflow and analytics

17. **How does an investigation survive interruption?** Persist workflow state and step evidence so a reviewer can resume a pending case.
18. **How do you avoid double application?** Check the active revision and decision state inside the write transaction. Repeating a completed decision must leave one change.
19. **Who can write?** Steward and admin workflows authorise mutations on the server. Analysts have read access. UI visibility alone provides no protection.
20. **How are organisations separated?** Authenticated membership supplies transaction-local organisation context. Database row policies and scoped keys restrict records.
21. **How does the copilot generate SQL?** Resolve the question to a metric, grouping and filters, validate the plan and compile a parameterised query against approved views.
22. **What limits a mistaken plan?** Read-only execution, restricted grants, query time and result limits bound the operation. Unsupported requests receive guidance.
23. **How is accuracy measured?** Compare results with independent reference queries. A query that executes can still count the wrong population.
24. **How do follow-ups work?** The prior authorised result supplies metric and grouping context. “Top five” then limits that result. Invalid context requires clarification.
25. **How would you measure value?** Estimate time saved times labour cost, subtract operating costs and compare with an observed baseline in a pilot. The dashboard uses editable assumptions.

## Résumé evidence

Use only claims you can demonstrate and explain. [Release evidence](release.md) documents the datasets and limitations.

- Built a FastAPI, React and PostgreSQL catalogue quality workflow with versioned imports, human approvals, audit history and reversible corrections.
- Evaluated hybrid duplicate retrieval on Abt–Buy, recovering 220 of 220 held-out links within five suggestions and measuring 87.44% end-to-end F1 for the random forest.
- Implemented a read-only SQL copilot with scoped views and validated filters, checking 70 offline questions including unsupported and denied requests.
- Automated desktop and mobile Chromium tests for catalogue import, quality review, correction and source-level analytics using disposable PostgreSQL storage.
- Tested quality checks against seeded synthetic faults, identifying 30 of 37 injected price spikes and documenting missed cases.
