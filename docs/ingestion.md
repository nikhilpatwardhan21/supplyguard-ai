# Import a dataset

## Five-minute walkthrough

1. Sign in as the Northstar steward. On Data sources, register **Retail catalogue** with the **Products** domain.
2. Open **Datasets → Import dataset**. Select that source and enter **December catalogue**. Choose a local CSV or XLSX, or a prepared sample for this domain.
3. Preview up to 20 rows. Check the column types inferred from the first 100 rows. Assign each required field to a unique source column. Unmapped columns remain in the original row.
4. Confirm the import. Compare total, accepted and rejected counts. Missing cells count mapped blank or placeholder fields. Warnings count annotations, so a row with a warning may still be accepted.
5. Filter for rejected records, download the rejected CSV, and correct your original file using the supplied record numbers. Use **New version** with the same source, dataset name and origin to submit the corrected full file. Select the previous version to verify its original values.
6. Sign in as an analyst to view and export without upload privileges. A different organisation cannot access the versions or exports.

Try this example with the first column manually mapped to SKU.

```csv
catalogue_code,name,price
001,Motor assembly,$249.80
002,Power unit,unknown-cost
003,Temperature sensor,
```

The first and third rows are accepted. The second has an invalid price. The third is missing an optional price, which stays null. A missing price is never silently treated as zero.

![Column mapping for a two-row example](import-mapping.png)

## Prepare samples

Run these from the project root with Python 3.12. Downloads require curl. Skip the download if working offline.

```powershell
python scripts/download_data.py
python scripts/seed_demo.py --seed 42 --rate 0.04
```

The first command checks pinned SHA-256 digests and schema/count expectations. It reads three fixed members of the [Abt-Buy archive](https://codeload.github.com/dchud/ddbench/zip/refs/heads/master) and the [SCMS shipment CSV](https://raw.githubusercontent.com/MSadriAghdam/Supply-Chain-Prediction_Neural-Network-ML/main/SCMS_Delivery_History_Dataset.csv). A changed archive requires manual verification. For offline preparation use `python scripts/download_data.py --cache PATH` with the original archive named dd.zip and the shipment CSV named scms.csv. Alternatively upload a local file directly.

The second command generates reproducible ERP, CRM and Supplier Portal records covering five warehouses. The per-row injection rate is configurable. Known faults include aliases, missing fields, duplicate records, incompatible descriptions, price spikes, unit errors, bad dates, invalid SKUs and negative quantities. The generator writes original values and issue labels in data/labels, alongside the separate public match labels. This directory is excluded from version control and container mounts. Keep labels away from normal uploads.

Only place demonstration data in data/raw and data/synthetic. Their allowlisted samples are available to stewards and admins across the local demo installation. Imported rows are organisation-specific. The API mounts these directories read-only. An exact digest match to a prepared sample determines its origin. Other local files are marked Upload. Modified samples become uploads and start a different history. Prepared samples are never automatically inserted into a user's workspace.

| Registered domain | Sample | Rows | Required mapping |
| --- | --- | ---: | --- |
| Products | Abt.csv | 1,081 | sku, name |
| Products | Buy.csv | 1,092 | sku, name |
| Shipments | SCMS.csv | 10,324 | line_id, vendor |
| Products | products.csv | 5,000 | sku, name |
| Suppliers | suppliers.csv | 200 | supplier_name |
| Purchase orders | orders.csv | 10,000 | order_id, sku, quantity |
| Inventory | inventory.csv | 5,000 | warehouse, sku, quantity, unit |

A shipment row is a line item. Do not assume a one-to-one relationship with shipments or link healthcare records to retail products. Textual freight notes are preserved as warnings with null numeric cost. Accepted means structurally readable. Phase 3 will evaluate business validity, including suspect prices and quantities.

## Formats and limits

- CSV accepts UTF-8 with or without BOM, UTF-16 with BOM and Windows-1252 fallback. Choose comma, semicolon, tab or pipe delimiters. Provide unique non-empty headers.
- XLSX accepts one worksheet. Formula text is never evaluated. Values are decoded as cell values, not visual formatting. Keep leading-zero identifiers as text. Macro-enabled workbooks are unsupported.
- Currency symbols $, £, € and ₹ map to USD, GBP, EUR and INR. Use a dot decimal separator, optional comma thousands groups and a three-letter currency code. Decimal values are stored as exact strings. No exchange rates are assumed. Units are normalised by spelling only.
- Prefer ISO dates. Slash dates with the year last use day/month/year. The importer also reads dates such as 2-Jun-06. Record 2 is the first data record after the header, independent of embedded line breaks.
- Default 50 MiB per file, 120 columns, 100,000 data records, 1.5 million cells and 32,767 characters per cell. Workbook expansion is limited to 80 MB. Keep the nginx body ceiling above MAX_UPLOAD_SIZE_MB to allow for multipart overhead. The local MVP parses bounded files in memory. The progress indicator shows processing stages, not a percentage.
- Spreadsheet exports prefix potentially executable text with an apostrophe. The database preserves the source cell values.

## API and storage

Use the authenticated session cookie. Both POST requests require the current X-CSRF-Token. Base path is /api/v1/datasets.

| Method and suffix | Purpose |
| --- | --- |
| GET /samples | Prepared file metadata for writers |
| POST /upload | Multipart source_id, name and either file or sample. Returns a preview, suggested mapping, deterministic dataset ID and checksum. No persistent write. |
| POST /{id}/confirm-mapping | Repeat the input with checksum and a JSON mapping of canonical fields to headers. Rechecks role, source, digest and mappings. |
| GET base path | Latest version per dataset, limit and offset supported |
| GET /{id} and /{id}/versions | Latest detail and entire import history |
| GET /{id}/preview | Return 20 rows at offset. Optional version and status (all, accepted, rejected or warnings). |
| GET /{id}/export | Download a CSV for the selected version and accepted or rejected status. |

The original file is read twice without permanent file staging. The database stores decoded rows, filename, encoding, provenance, headers, mappings, SHA-256, upload time, version and job counts. It does not keep the binary workbook. Dataset identity combines source, origin and case-insensitive name. A transaction-scoped advisory lock serialises submissions for that identity. A checksum constraint prevents replays. A changed file increments the version.

Each input record is immutable in raw_records with its ordinal, errors and warnings. Accepted rows receive revision 1 in record_versions using canonical field names. This staging layer preserves missing and conflicting identifiers without inventing business keys. Reference joins and quality scoring come later. Rejected rows stay traceable. The import, job and audit entry commit together or roll back together.

## Verification

Follow [development setup](development.md), install the updated backend dependencies and prepare both sample sets before pytest. Without samples the optional full-import test is skipped. Rebuild images before the browser script. Tests use isolated databases, exercise retries, simulate a failed second batch and confirm that role checks and row policies apply to import and export.
