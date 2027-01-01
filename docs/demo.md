# A steward’s first shift

A depot receives a catalogue with a missing motor price. Another branch and the supplier list the same part under different identifiers. A steward checks the evidence, corrects the depot record and asks which sources still need review.

## Prepare before presenting

Start Docker Desktop in Linux container mode. Use Python 3.12 and PowerShell from the repository root.

```powershell
.\scripts\start.ps1 -Seed
python scripts/prepare_demo.py
```

The first command builds the application and seeds local accounts. The second signs in locally as the steward and imports **Synthetic Depot**, **Synthetic Supplier** and **Synthetic Branch** through the normal preview and confirmation APIs. It compares Depot and Branch separately against Supplier. No external inference or downloaded weights are needed. Keep the generated .env private. Run with `--suffix rehearsal2` for separate sources after changing the data.

Open [the local app](http://127.0.0.1:5180). Use steward@north.example.com and DEMO_PASSWORD from .env. The fictional invoice for this exercise lists Motor MX20 2HP at INR 2,400 per EA. No actual purchase or ERP update occurs.

## Three minutes

| Time | Action and narration |
| --- | --- |
| 0:00–0:30 | Sign in and select Synthetic Depot in Data quality. “I’m the steward responsible for making this catalogue safe for purchasing.” |
| 0:30–1:00 | Run checks. Open Anomalies and inspect D-112 at INR 24,000. “Most comparable motors are near 2,400. I’ll request evidence before changing an unusual price.” |
| 1:00–1:30 | In product matching open the Depot and Supplier comparison. Search MX20. Compare names, power, units and identifiers. “We have the same fictional part under two SKUs. A suggestion stays pending until a person decides.” |
| 1:30–2:20 | Return to Depot’s Issues. Open Missing value for Depot-20 and Investigate issue. Enter 2400 as proposed price, record the synthetic invoice check, Save proposal and Approve correction. Show revision 2 and the updated score. |
| 2:20–3:00 | Ask the SQL copilot “Which sources have unresolved duplicates?” Expand Source, filters and SQL. Show the table and chart. “Fixing a price and resolving a duplicate are separate decisions.” |

## Five minutes

| Time | Action and narration |
| --- | --- |
| 0:00–0:40 | Sign in. Identify the three synthetic sources on the dashboard. Explain that a catalogue is a list of parts, while an ERP is the business system that uses it for orders and stock. |
| 0:40–1:20 | Run checks on Depot. Note the score. Compare the empty price with the statistical outlier. Explain the difference between a missing value and an uncertain signal. |
| 1:20–2:05 | Compare MX20 in the two catalogues. For a real-data presentation use the verified Linksys example below as well. Discuss how changing one model number can invalidate a match. Leave the comparison pending. |
| 2:05–3:10 | Investigate the empty price. Show the original record, evidence and validation. Enter 2400 and cite the fictional supplier invoice in reviewer notes. Save and approve. Compare the score and revision, then show Audit history in Operations. An approved record revision preserves the original file. |
| 3:10–4:10 | Ask “Which sources have unresolved duplicates?” Check the source names and counts, expand SQL, switch to the chart and ask “Top five”. Counts represent candidate pairs. They do not measure money saved or confirmed duplicate products. |
| 4:10–5:00 | In Operations open the matching evaluation. Identify whether it is a reference or local run. Explain the speaker mount false positive and the 22 forest false positives in the reference test. End with the need for human approval. |

## Real pair rehearsal

Follow the [data preparation instructions](matching.md) for Abt and Buy. The downloads need network access. Register two Products sources, import Abt.csv and Buy.csv separately from samples, confirm both mappings and compare Abt against Buy. Search EZXS88W. Compare Abt **38477** and Buy **10011646**, both Linksys EtherFast 8-port switch listings. The benchmark mapping links these IDs. The independent integration test checks that the pair appears in search results. Keep these public results separate from the motor example.

A difficult case in the Phase 4 report links Abt 10101 and Buy 90106210 despite differing speaker mount identifiers. Ask what evidence would justify overriding the similarity score. The [matching study](matching.md) documents this error and a missed link.
