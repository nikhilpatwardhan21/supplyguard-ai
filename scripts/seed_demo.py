"""Generate a seeded enterprise fixture. Do not load labels into the application."""

import argparse
import csv
import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data"


def generate(seed=42, rate=0.04, root=ROOT):
    if not 0 <= rate <= 1:
        raise ValueError("rate must be between 0 and 1")
    rng = random.Random(seed)
    folder = root / "synthetic"
    labels = root / "labels"
    for path in (folder, labels):
        path.mkdir(parents=True, exist_ok=True)
    sources = ["ERP", "CRM", "Supplier Portal"]
    truth = []
    manifest = {}

    def write(name, rows):
        path = folder / name
        with path.open("w", newline="", encoding="utf8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            for i, row in enumerate(rows, 2):
                original = row.copy()
                faults = []
                if rng.random() < rate and i > 2:
                    if name == "products.csv":
                        issue = rng.choice(
                            [
                                "duplicate",
                                "missing manufacturer",
                                "missing price",
                                "price spike",
                                "invalid SKU",
                                "conflicting description",
                            ]
                        )
                        if issue == "duplicate":
                            row = rows[i - 3].copy()
                        elif issue == "missing manufacturer":
                            row["manufacturer"] = ""
                        elif issue == "missing price":
                            row["price"] = ""
                        elif issue == "price spike":
                            row["price"] *= 10
                        elif issue == "invalid SKU":
                            row["sku"] = "?"
                        else:
                            row["description"] = "Incompatible 99 kV variant"
                    elif name == "suppliers.csv":
                        issue = "alias"
                        row["supplier_name"] = row["supplier_name"].replace(
                            "Limited", "Ltd."
                        )
                    elif name == "orders.csv":
                        issue = rng.choice(
                            ["duplicate order", "invalid date", "negative quantity"]
                        )
                        if issue == "invalid date":
                            row["order_date"] = "2025-02-30"
                        elif issue == "negative quantity":
                            row["quantity"] *= -1
                        else:
                            row = rows[i - 3].copy()
                    else:
                        issue = "unit conversion"
                        row["unit"] = "g"
                    faults.append(issue)
                    truth.append(
                        {
                            "file": name,
                            "line": i,
                            "issues": faults,
                            "original": original,
                        }
                    )
                writer.writerow(row)
        manifest[name] = {
            "seed": seed,
            "rate": rate,
            "rows": len(rows),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }

    def supplier(i):
        return f"S{i:04}"

    def sku(i):
        return f"P{i:05}"

    write(
        "suppliers.csv",
        [
            {
                "supplier_id": supplier(i),
                "supplier_name": f"Vendor {i} Limited",
                "source": sources[i % 3],
            }
            for i in range(200)
        ],
    )
    write(
        "products.csv",
        [
            {
                "sku": sku(i),
                "name": f"Motor {i}",
                "description": f"Motor {i} 220V",
                "manufacturer": f"Factory {i % 35}",
                "price": rng.randint(10, 999),
                "currency": "INR",
                "supplier_id": supplier(i % 200),
                "source": sources[i % 3],
            }
            for i in range(5000)
        ],
    )
    write(
        "orders.csv",
        [
            {
                "order_id": f"PO{i:06}",
                "sku": sku(i % 5000),
                "supplier_id": supplier(i % 200),
                "quantity": rng.randint(1, 200),
                "order_date": (date(2025, 1, 1) + timedelta(days=i % 365)).isoformat(),
                "source": sources[i % 3],
            }
            for i in range(10000)
        ],
    )
    write(
        "inventory.csv",
        [
            {
                "warehouse": f"WH{i % 5 + 1}",
                "sku": sku(i),
                "quantity": rng.randint(1, 300),
                "unit": "kg",
                "source": "ERP",
            }
            for i in range(5000)
        ],
    )
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf8"
    )
    (labels / "faults.json").write_text(json.dumps(truth), encoding="utf8")
    print(len(truth), "labelled faults")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--rate", type=float, default=0.04)
    args = p.parse_args()
    generate(args.seed, args.rate)
