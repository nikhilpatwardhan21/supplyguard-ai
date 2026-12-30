# Product matching and evaluation

In **Datasets**, import Abt.csv and Buy.csv as separate Products datasets from the prepared samples. Open **Product matching**, choose the two catalogues and select **Find matches**. The app uses the latest version of each. Repeating a comparison with the same versions, orientation and scoring configuration returns the saved result.

Search by SKU or name and filter by strength or reviewer status. Expand a row to compare source fields, conflicts, missing evidence and retrieval ranks. A rank describes where the product appeared in a shortlist. The score summarises the evidence for that particular pair. Multiple valid links can exist.

![Reviewing two similar products with different model codes and capacities](matching.png)

Admins and stewards can flag a pair for investigation, mark it distinct, defer it or send it for merge review. Each changed status records the actor, time and candidate in the audit log. Analysts have read-only access. These actions preserve both records. Approval and application of changes belong to Phase 5.

## Local setup

The default checkout supports lexical comparisons without downloading weights. To enable semantic retrieval and reproduce the benchmark, start the local database, install the locked backend dependencies as described in [development](development.md), then run from the repository root in PowerShell.

```powershell
.\scripts\native.ps1
python scripts/download_data.py
python scripts/download_minilm.py
python scripts/seed_demo.py
Set-Location backend
python evaluate_matches.py
python evaluate_quality.py
Set-Location ..
docker compose up -d --build --wait
```

The download helper verifies SHA-256 hashes for the tokenizer and AVX2 quantised ONNX weights from [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41). Inference runs locally. Compose mounts data/models/minilm read-only. The API never receives the labels directory. The evaluation saves a logistic ranker as numeric JSON in that local model folder. The application displays the active mode for each comparison.

- **Lexical heuristic** uses only local string comparisons.
- **MiniLM + heuristic** adds 384-dimensional mean-pooled name embeddings.
- **MiniLM + logistic** uses the exported logistic model and validation calibration. The compact JSON coefficients avoid loading pickled estimators. The forest is an offline comparator.

The interactive endpoint accepts two distinct Products datasets of the same origin, each with 1–2,000 accepted records. Raw uploads and rejected records stay in ingestion. The endpoint works synchronously. It builds a catalogue-local TF-IDF index, uses a session-local pgvector table, and stores up to 20 unique candidates per source record. Above 1,500 target records it uses lexical blocks and HNSW for vector search. The application treats missing or incomparable currency as unavailable price evidence. Review scores are not guaranteed probabilities for new catalogues.

## Abt–Buy experiment

The seed-42 split groups all connected labelled IDs before any fitting or negative sampling. Each connected component belongs to one partition, including products with multiple valid links. The script writes the ID assignments and results to ignored files under artifacts/evaluation. Score thresholds are fixed on validation before testing. The test includes only its own target catalogue, so the historical full-catalogue baseline is not directly comparable.

| Partition | Abt records | Buy records | Labelled links |
| --- | ---: | ---: | ---: |
| Train | 649 | 653 | 656 |
| Validation | 216 | 220 | 221 |
| Test | 216 | 219 | 220 |

Names use Unicode NFKC, case folding and selected brand and unit aliases. The matcher preserves alphanumeric model codes, extracts capacities and compares numeric prices. It infers a brand token when manufacturer data is missing. Names are capped at 512 characters, description features at 500 and encoder inputs at 64 tokens. Brand inference is weak evidence. Manufacturer is not a hard filter because Abt lacks a dedicated field. The benchmark assumes both reference catalogues use USD. The app requires an explicit or parsed common currency.

### Retrieval

Each entry is the number of held-out labelled links found out of 220. The hybrid reranks the union of the five shortlists. Character TF-IDF was fitted on training names only. Embeddings use a frozen model.

| Method | Top 1 | Top 5 | Top 10 | Top 20 |
| --- | ---: | ---: | ---: | ---: |
| Token Jaccard | 179 | 213 | 215 | 219 |
| Character TF-IDF | 188 | 219 | 220 | 220 |
| RapidFuzz token sort | 167 | 210 | 211 | 213 |
| Exact model | 140 | 141 | 141 | 141 |
| MiniLM with pgvector | 181 | 217 | 219 | 220 |
| Hybrid | 200 | 220 | 220 | 220 |

Hybrid recall reached 90.91% at rank one and 100% at ranks five, ten and twenty. All 220 links survived retrieval. The test retrieval step took 2.384 seconds. Encoding all 2,173 names took 33.37 seconds separately. A separate full-catalogue API smoke test saved 21,620 pairs in 27.83 seconds. These single-run timings include different workloads and machine load.

### Pair decisions

Training uses retrieved hard negatives plus up to three sampled extra negatives per source and balanced class weights. Features include token overlap, token sort and set similarity, character similarity, embedding cosine, manufacturer and brand agreement, model conflicts, description overlap, relative price gap, capacity, units and missingness. Validation fits sigmoid calibration and chooses an F1 threshold plus a review interval targeting 98% recall at its lower edge and 98% precision at its upper edge. The interval marks ambiguous cases. Humans can review any band.

Each classifier scored 4,320 retrieved test pairs. Average precision summarises the precision-recall curve. The confusion counts follow TN / FP / FN / TP order. Candidate and end-to-end recall coincide here because retrieval retained every labelled test link.

| Model | Precision | Recall | F1 | Average precision | Brier | Confusion counts | Scoring time |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| Heuristic | 77.73% | 87.27% | 82.23% | 0.9201 | 0.0122 | 4045 / 55 / 28 / 192 | 48.44 ms |
| Logistic | 82.98% | 88.64% | 85.71% | 0.9155 | 0.0131 | 4060 / 40 / 25 / 195 | 2.02 ms |
| Random forest, 120 trees | 89.52% | 85.45% | 87.44% | 0.9479 | 0.0103 | 4078 / 22 / 32 / 188 | 102.84 ms |

| Model | Lower / F1 / strong thresholds | Ambiguous share | False strong suggestions |
| --- | --- | ---: | ---: |
| Heuristic | 0.0216 / 0.2017 / 0.8469 | 9.17% | 6/160 (3.75%) |
| Logistic | 0.0191 / 0.6576 / 0.8367 | 5.32% | 15/171 (8.77%) |
| Forest | 0.0414 / 0.5993 / 0.9405 | 3.29% | 6/166 (3.61%) |

No automatic merges were performed, so actual false merge rate is undefined. The last column estimates the risk of accepting strong suggestions blindly. Retrieval exceeded the 97% top-ten goal. Classification missed the 95% precision and 90% F1 goals. The test set was not used for threshold adjustment.

**Example errors.** All three methods linked Abt 10101 with Buy 90106210 despite differing speaker mount identifiers. They missed the labelled link between Abt 6284 and Buy 202812567, where the names use Bose and Boss and the shorter record omits details. Unlabelled pairs are treated as negatives for this benchmark.

## Synthetic fault coverage

The separate seed-42 fixture contains 802 direct injections. Each cell gives hits / flags. A copied row can contain an inherited fault without its own injection label. Precision is undefined with zero flags.

| Fault | Labels | Rules | Hybrid | Hybrid precision | Hybrid recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Price spike | 37 | 0 / 0 | 30 / 30 | 100% | 81.08% |
| Missing price | 24 | 24 / 24 | 24 / 24 | 100% | 100% |
| Missing manufacturer | 22 | 22 / 22 | 22 / 22 | 100% | 100% |
| Repeated product key | 44 | 44 / 44 | 44 / 44 | 100% | 100% |
| Invalid SKU | 30 | 30 / 30 | 30 / 30 | 100% | 100% |
| Negative order quantity | 127 | 127 / 128 | 127 / 128 | 99.22% | 100% |
| Invalid order date | 118 | 118 / 121 | 118 / 121 | 97.52% | 100% |
| Repeated order key | 151 | 151 / 151 | 151 / 151 | 100% | 100% |
| Conflicting description | 41 | 0 / 0 | 0 / 0 | — | 0% |
| Unit conversion | 200 | 0 / 0 | 0 / 0 | — | 0% |
| Supplier alias | 8 | 0 / 0 | 0 / 0 | — | 0% |

The last three types lack a description specification, a trusted SKU unit catalogue or supplier alias detection in this run. The report marks them unsupported. Missed spikes include product file records 869, 1595 and 2890. Analysis took 4.398 seconds for products, 0.743 for orders, 0.305 for inventory and 0.009 for suppliers. See [quality rules](quality.md) for the statistical methods.

## API under /api/v1

- POST /datasets/{id}/match accepts target, version and target_version. Repeated requests reuse the saved comparison.
- GET /match-runs lists the organisation's saved comparisons.
- GET /matches accepts run_id, search, label, stage and offset. Each page contains up to 20 pairs.
- GET /matches/{id} returns field values and score evidence.
- POST /matches/{id}/review accepts a state of Investigate, Merge review, Deferred or Distinct. POST /matches/{id}/mark-distinct is a shortcut. Repeating the same decision leaves the audit trail unchanged.
