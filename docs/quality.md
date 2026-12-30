# Reviewing data quality

Open **Datasets**, select an import version and choose **View data quality**. An admin or steward can **Run checks**. Analysts can inspect saved results. The analysis includes rejected records and preserves the upload. To follow along, import this CSV into a Products source.

```csv
sku,name,price
A1,Motor,20
A2,Bearing,-4
A3,Housing,bad-number
```

Select **Validity** to see the two failures. Open either issue to inspect its rule, observed and expected values, original cells and record number. The header is record 1. Use **Columns** to inspect missing rates, distinct values, repeats beyond the first occurrence, invalid formats and the five most frequent populated values. Numeric statistics use parseable values, including negative numbers, with population standard deviation. A malformed number counts as an invalid format. A negative price parses correctly and fails a separate business rule.

![Quality dashboard with a 94.81 score on the example CSV](quality.png)

## How SupplyGuard calculates the score

This project defines each dimension as 100 times the fraction of applicable checks that passed. Each failed check contributes one issue. Multiple checks can fail on the same record. Severity prioritises review and does not change the score.

| Dimension | Default weight | Denominator and failure conditions |
| --- | ---: | --- |
| Completeness | 25 | One check per mapped cell. A blank or recognised null fails. Required fields have higher priority. |
| Uniqueness | 25 | One check per complete key with a usable SKU where applicable. Each occurrence after the first fails. |
| Validity | 20 | One width check per record and one check per applicable format, allowed category, unit or numeric constraint. A malformed value fails parsing and skips dependent range checks. Prices and pack sizes must be positive. Quantities and amounts must be non-negative. |
| Consistency | 20 | One check per applicable relationship. Conflicting names for the same SKU, unknown reference IDs, inconsistent units, delivery or scheduling before the order, and order totals differing from quantity times price by more than 0.01 fail. |
| Timeliness | 10 | One check per parseable mapped updated_at value. Future dates or dates more than 90 days before the UTC import date fail by default. Order dates alone cannot establish freshness. |

Multiply each dimension percentage by its weight, add the products and divide by the sum of applicable weights. With only timeliness unavailable the divisor is 90. A zero divisor yields **Insufficient data**. Dimension percentages are rounded to four decimal places before aggregation.

In the example, all nine completeness checks and three uniqueness checks pass. Nine of eleven validity checks pass. Consistency and timeliness have no applicable checks. The result is **(25 × 100 + 25 × 100 + 20 × 100 × 9/11) / 70 = 94.81**. The browser test verifies this result on both screen sizes.

Keys are SKU for products, supplier ID for suppliers, line ID for shipments, warehouse plus SKU for inventory, and order ID plus SKU for purchase orders. A repeated key is a review candidate. Multiple order lines may legitimately share a key. No record is merged, corrected or closed automatically.

## Saved runs and settings

Use **Data quality** to select a source, dataset and version. Filter issues by severity, rule, dimension or status. Issues start open. Resolution belongs to the later remediation workflow. Admins can change weights, severity, allowed categories, freshness, peer thresholds and reference catalogues in **Settings**. Choose a compatible catalogue from the same organisation and origin with the required identifier mapped. Reference checks are opt-in.

Each run saves settings, version IDs, mappings, metrics, profiles, issue evidence and an audit event. Repeating the latest analysis with unchanged inputs returns that run. Settings from the latest run become the dataset defaults. History contains measured runs only. The dashboard shows a score change only when both runs have the same complete unique key set, mappings, settings, reference versions and dimension check counts. The identity check cannot prove that an identifier was never reassigned.

## Anomaly review

Deterministic signals include invalid date sequences, malformed amounts and negative quantities. Select **Anomalies** to review signals alongside peer ranges and previous product prices. A rule failure may appear in both tabs and counts once. Statistical outliers, price-change signals and unavailable freight notes do not add score penalties.

Price comparisons require currency and a product family. Product names without a category use a fallback that removes a trailing numeric suffix. This heuristic can group different models. Quantities require a SKU or description and a unit. Groups separate unit, pack size and currency. Shipments require both unit and pack size. Missing context and groups smaller than 12 by default are reported separately. Previous-version comparisons require a matching SKU and peer group and use a factor of three by default.

Peer bounds use 1.5 interquartile ranges beyond each quartile, widened where needed to include the median ± 3.5 scaled median absolute deviations. Flat groups use ±50% around the median. With at least 100 observations and 10 distinct values, a 40-tree Isolation Forest with seed 42 supplies supporting evidence. It cannot force a flag. Investigate pack changes, currencies and source records before taking action.

## Offline benchmark

Run from the repository root with the project environment active. The generator recreates local synthetic fixtures. The evaluation script reads the answer key separately from the application.

```powershell
python scripts/seed_demo.py --seed 42 --rate 0.04
Set-Location backend
python evaluate_quality.py
```

| Injected fault | Labels | Rules hits / flags | Hybrid hits / flags | Hybrid precision | Hybrid recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Product price spike | 37 | 0 / 0 | 30 / 30 | 100% | 81.08% |
| Negative order quantity | 127 | 127 / 128 | 127 / 128 | 99.22% | 100% |
| Invalid order date | 118 | 118 / 121 | 118 / 121 | 97.52% | 100% |

The rules baseline has undefined precision and zero recall for price spikes. Seven spikes escaped detection. Copied rows can carry invalid values without the corresponding direct injection label. This original summary covers three fault types in one seeded fixture. The [Phase 4 report](matching.md) expands coverage to all eleven injected types. They do not estimate production accuracy or held-out performance.

## API

All paths use the /api/v1 prefix and the existing session and CSRF controls.

- POST /datasets/{id}/analyse?version=N runs checks with an optional admin settings body.
- GET /datasets/{id}/health returns saved runs and rule defaults.
- GET /datasets/{id}/profile?run_id=UUID reads a saved column profile.
- GET /quality/issues supports run_id, source_id, severity, rule, state, dimension, anomalies, sort, offset and limit. Without a run ID it uses the most recently analysed run for each dataset.
- GET /quality/issues/{id} returns evidence with the original source record.
