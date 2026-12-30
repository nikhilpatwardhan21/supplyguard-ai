"""Measure the actual saved rule types against direct injections, offline only."""

import json
from datetime import date
from pathlib import Path
from time import perf_counter

from app.quality import Settings, analyse
from app.tabular import parse, schema

CASES = {
    "products.csv": (
        "Products",
        {
            "price spike": ("price", "Statistical outlier"),
            "missing price": ("price", "Missing value"),
            "missing manufacturer": ("manufacturer", "Missing value"),
            "duplicate": ("sku", "Repeated identifier"),
            "invalid SKU": ("sku", "SKU format"),
            "conflicting description": None,
        },
    ),
    "orders.csv": (
        "Purchase orders",
        {
            "negative quantity": ("quantity", "Non-negative quantity"),
            "invalid date": ("order_date", "Invalid format"),
            "duplicate order": ("order_id + sku", "Repeated identifier"),
        },
    ),
    "inventory.csv": ("Inventory", {"unit conversion": ("unit", "Compatible units")}),
    "suppliers.csv": ("Suppliers", {"alias": None}),
}


def evaluate(root):
    labels = json.loads((root / "labels" / "faults.json").read_text())
    answer = {}
    for filename, (domain, targets) in CASES.items():
        headers, rows, _ = parse((root / "synthetic" / filename).read_bytes(), filename)
        _, _, mapping = schema(domain, headers)
        start = perf_counter()
        _, _, issues = analyse(domain, headers, mapping, rows, Settings(), date(2026, 1, 1))
        elapsed = round(perf_counter() - start, 3)
        for target, rule in targets.items():
            truth = {x["line"] for x in labels if x["file"] == filename and target in x["issues"]}
            report = {
                "dataset_seconds": elapsed,
                "supported": bool(rule and target != "unit conversion"),
            }
            for mode in ["rules", "hybrid"]:
                flags = {
                    i["index"] + 2
                    for i in issues
                    if (i["evidence"]["field"], i["rule"]) == rule
                    and (mode == "hybrid" or i["evidence"]["method"] in (None, "Rule"))
                }
                hits = len(truth & flags)
                report[mode] = {
                    "labelled": len(truth),
                    "flagged": len(flags),
                    "hits": hits,
                    "precision": round(hits / len(flags), 4) if flags else None,
                    "recall": round(hits / len(truth), 4) if truth else None,
                    "miss_examples": sorted(truth - flags)[:3],
                }
            answer[target] = report
    return answer


if __name__ == "__main__":
    print(json.dumps(evaluate(Path(__file__).resolve().parents[1] / "data"), indent=2))
