"""Offline benchmark. Never expose the answer key to the running API."""

import json
from datetime import date
from pathlib import Path

from app.quality import Settings, analyse
from app.tabular import parse, schema


def evaluate(root):
    labels = json.loads((root / "labels" / "faults.json").read_text())
    answer = {}
    for filename, domain, target, field in [
        ("products.csv", "Products", "price spike", "price"),
        ("orders.csv", "Purchase orders", "negative quantity", "quantity"),
        ("orders.csv", "Purchase orders", "invalid date", "order_date"),
    ]:
        headers, rows, _ = parse((root / "synthetic" / filename).read_bytes(), filename)
        _, _, mapping = schema(domain, headers)
        _, _, issues = analyse(domain, headers, mapping, rows, Settings(), date(2026, 1, 1))
        truth = {x["line"] for x in labels if x["file"] == filename and target in x["issues"]}
        report = {}
        for mode in ["rules", "hybrid"]:
            flags = {
                i["index"] + 2
                for i in issues
                if i["evidence"]["field"] == field
                and i["evidence"]["method"]
                and (mode == "hybrid" or i["evidence"]["method"] == "Rule")
                and i["rule"] != "Missing value"
            }
            hits = len(truth & flags)
            report[mode] = {
                "labelled": len(truth),
                "flagged": len(flags),
                "hits": hits,
                "precision": round(hits / len(flags), 4) if flags else None,
                "recall": round(hits / len(truth), 4) if truth else None,
            }
        answer[target] = report
    return answer


if __name__ == "__main__":
    print(json.dumps(evaluate(Path(__file__).resolve().parents[1] / "data"), indent=2))
