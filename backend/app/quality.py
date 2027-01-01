"""Deterministic quality calculations over one immutable import version."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
import pandera.pandas as pa
from pydantic import BaseModel, ConfigDict, Field

from app.tabular import DOMAINS, MONEY, NULLS, UNITS, infer, normalize
from app.telemetry import stage, warn

WEIGHTS = {
    "Completeness": 25,
    "Uniqueness": 25,
    "Validity": 20,
    "Consistency": 20,
    "Timeliness": 10,
}
KEYS = {
    "Products": ["sku"],
    "Suppliers": ["supplier_id"],
    "Shipments": ["line_id"],
    "Inventory": ["warehouse", "sku"],
    "Purchase orders": ["order_id", "sku"],
}
NUMERIC = MONEY | {"quantity", "pack_size"}
DATES = {"scheduled", "delivered", "order_date", "updated_at"}
LEVELS = ("Critical", "High", "Medium", "Low")
RULES = {
    "Required field": "Critical",
    "Missing value": "Low",
    "Repeated identifier": "High",
    "Invalid format": "High",
    "Malformed row": "High",
    "Non-negative amount": "High",
    "Positive price": "High",
    "Non-negative quantity": "Critical",
    "Valid email": "Medium",
    "SKU format": "Medium",
    "Allowed category": "Medium",
    "Known unit": "Medium",
    "Date order": "High",
    "Reference lookup": "High",
    "Compatible units": "High",
    "Line total": "Medium",
    "Identifier conflict": "High",
    "Freshness": "Medium",
    "Statistical outlier": "High",
    "Price change": "High",
    "Unavailable freight": "Low",
    "Positive pack size": "High",
}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weights: dict[str, int] = Field(default_factory=lambda: WEIGHTS.copy())
    categories: list[str] = Field(default_factory=list, max_length=100)
    max_age_days: int = Field(90, ge=1, le=36500)
    price_factor: float = Field(3, ge=1.1, le=100)
    min_group: int = Field(12, ge=8, le=1000)
    supplier_catalog: str | None = None
    product_catalog: str | None = None
    severity: dict[str, str] = Field(default_factory=dict)

    def validate_options(self):
        return (
            self.weights.keys() == WEIGHTS.keys()
            and all(0 <= v <= 100 for v in self.weights.values())
            and sum(self.weights.values()) > 0
            and self.severity.keys() <= RULES.keys()
            and all(v in LEVELS for v in self.severity.values())
            and all(0 < len(c.strip()) <= 80 for c in self.categories)
        )


def numeric(v):
    try:
        n = float(v)
        return n if np.isfinite(n) and abs(n) < 1e100 else None
    except (ValueError, TypeError, OverflowError):
        return None


def profile(headers, rows, mapping, clean, invalid):
    reverse = {col: k for k, col in mapping.items()}
    profiles = []
    for j, h in enumerate(headers):
        field = reverse.get(h)
        original = [row[j].strip() if j < len(row) else "" for row in rows]
        values = [v for v in original if v.lower() not in NULLS]
        kind = (
            "decimal"
            if field in NUMERIC
            else "date"
            if field in DATES
            else "identifier"
            if field and (field.endswith("_id") or field == "sku")
            else infer(values[:100])
        )
        counts = Counter(values)
        info = {
            "column": h,
            "field": field,
            "type": kind,
            "total": len(rows),
            "missing": len(rows) - len(values),
            "missing_pct": round(100 * (len(rows) - len(values)) / len(rows), 2),
            "unique": len(counts),
            "duplicates": len(values) - len(counts),
            "invalid": len(invalid.get(field, [])),
            "top": [[v[:120], n] for v, n in counts.most_common(5)],
        }
        if kind in ("decimal", "integer"):
            nums = (
                [numeric(r.get(field)) for r in clean]
                if field in NUMERIC
                else [numeric(v.replace(",", "")) for v in values]
            )
            series = pd.Series(nums, dtype="float64").dropna()
            if len(series):
                info["stats"] = {
                    k: round(float(v), 6)
                    for k, v in {
                        "min": series.min(),
                        "max": series.max(),
                        "mean": series.mean(),
                        "median": series.median(),
                        "stddev": series.std(ddof=0),
                        "p25": series.quantile(0.25),
                        "p75": series.quantile(0.75),
                    }.items()
                }
        profiles.append(info)
    return profiles


def bounds(values):
    q1, q3 = np.percentile(values, [25, 75])
    median = float(np.median(values))
    mad = float(np.median(np.abs(np.asarray(values) - median)))
    spread = q3 - q1
    if spread == 0 and mad == 0:
        return (median * 0.5, median * 1.5, "Median tolerance")
    low, high = q1 - 1.5 * spread, q3 + 1.5 * spread
    if mad > 0:
        low = min(low, median - 3.5 * 1.4826 * mad)
        high = max(high, median + 3.5 * 1.4826 * mad)
    return (max(0, float(low)), float(high), "IQR + MAD" if mad else "IQR")


def peers(row, field, domain):
    category = row.get("category") or row.get("product_group")
    if domain == "Products" and not category:
        # A trailing catalogue number may vary within the same product family.
        category = re.sub(r"\s+\d+$", "", row.get("name") or "")
    if field == "quantity":
        category = row.get("sku") or row.get("description")
        if not row.get("unit"):
            return None
    if not category or (field != "quantity" and not row.get("currency")):
        return None
    if domain == "Shipments" and not (row.get("unit") and row.get("pack_size")):
        return None
    return (
        category.casefold(),
        row.get("unit") or "item",
        row.get("pack_size") or "unspecified",
        row.get("currency") or "",
    )


def analyse(domain, headers, mapping, rows, cfg, as_of, refs=None, previous=None):
    refs = refs or {}
    previous = previous or {}
    required = DOMAINS[domain][0].split()
    metrics = {k: Counter() for k in WEIGHTS}
    issues = []
    invalid = defaultdict(set)
    clean = []
    seen = {}
    names = {}
    comparisons = defaultdict(list)
    anomalies = Counter()
    skipped = Counter()

    def check(i, dim, rule, field, value, expected, ok, method=None, **extra):
        if dim:
            metrics[dim]["checks"] += 1
        if ok:
            return
        if dim:
            metrics[dim]["failures"] += 1
        if method:
            anomalies[method] += 1
        issues.append(
            {
                "index": i,
                "rule": rule,
                "severity": cfg.severity.get(rule, RULES[rule]),
                "evidence": {
                    "dimension": dim or "Anomalies",
                    "field": field,
                    "observed": str(value if value is not None else "")[:500],
                    "expected": expected,
                    "method": method,
                    "line": i + 2,
                    **extra,
                },
            }
        )

    for i, row in enumerate(rows):
        raw = dict(zip(headers, row))
        record, errors, warnings, _ = normalize(row, headers, mapping, required)
        clean.append(record)
        check(
            i,
            "Validity",
            "Malformed row",
            "columns",
            len(row),
            f"{len(headers)} cells",
            len(row) == len(headers),
        )
        for field, col in mapping.items():
            original = raw.get(col, "").strip()
            present = original.lower() not in NULLS
            check(
                i,
                "Completeness",
                "Required field" if field in required else "Missing value",
                field,
                original,
                "A populated value",
                present,
                "Rule" if field in MONEY and not present else None,
            )
            if not present:
                continue
            value = record.get(field)
            if field == "freight" and warnings:
                check(
                    i,
                    None,
                    "Unavailable freight",
                    field,
                    original,
                    "Verify cost with the carrier",
                    False,
                )
                continue
            if field in NUMERIC | DATES | {"currency"}:
                valid = value is not None and (field not in NUMERIC or numeric(value) is not None)
                check(
                    i,
                    "Validity",
                    "Invalid format",
                    field,
                    original,
                    next((e for e in errors if e.startswith(field + ":")), f"Valid {field}"),
                    valid,
                    "Rule" if not valid else None,
                )
                if not valid:
                    invalid[field].add(i)
                    record[field] = None
                    continue
            if field == "email":
                ok = bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value))
                check(i, "Validity", "Valid email", field, value, "name@domain.tld", ok)
                if not ok:
                    invalid[field].add(i)
            if field == "sku":
                ok = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,79}", value))
                check(
                    i,
                    "Validity",
                    "SKU format",
                    field,
                    value,
                    "1–80 letters, digits, dots, slashes, underscores or hyphens",
                    ok,
                )
                if not ok:
                    invalid[field].add(i)
            if field in ("category", "product_group") and cfg.categories:
                check(
                    i,
                    "Validity",
                    "Allowed category",
                    field,
                    value,
                    ", ".join(cfg.categories),
                    value.casefold() in {v.strip().casefold() for v in cfg.categories},
                )
            if field == "unit":
                check(
                    i,
                    "Validity",
                    "Known unit",
                    field,
                    value,
                    "A recognised quantity unit",
                    value in UNITS.values(),
                )
            if field == "updated_at":
                age = (as_of - date.fromisoformat(value)).days
                check(
                    i,
                    "Timeliness",
                    "Freshness",
                    field,
                    value,
                    f"Updated within {cfg.max_age_days} days before import",
                    0 <= age <= cfg.max_age_days,
                )
        keys = KEYS[domain]
        key = tuple(record.get(k) for k in keys)
        if all(key) and i not in invalid["sku"]:
            first = seen.setdefault(key, i)
            check(
                i,
                "Uniqueness",
                "Repeated identifier",
                " + ".join(keys),
                " / ".join(key),
                "Unique key",
                first == i,
                first_line=first + 2,
            )
            if domain == "Products" and record.get("name"):
                name = record["name"]
                original = names.setdefault(key, name)
                if first != i:
                    check(
                        i,
                        "Consistency",
                        "Identifier conflict",
                        "name",
                        name,
                        original,
                        original.casefold() == name.casefold(),
                    )
        for field, lookup in refs.items():
            val = record.get(field)
            if not val:
                continue
            check(
                i,
                "Consistency",
                "Reference lookup",
                field,
                val,
                "Identifier in selected catalogue",
                val in lookup,
            )
            unit = lookup.get(val)
            if field == "sku" and unit and record.get("unit"):
                check(
                    i,
                    "Consistency",
                    "Compatible units",
                    "unit",
                    record["unit"],
                    unit,
                    record["unit"] == unit,
                )
        for start, end in [("order_date", "scheduled"), ("order_date", "delivered")]:
            if record.get(start) and record.get(end):
                check(
                    i,
                    "Consistency",
                    "Date order",
                    end,
                    record[end],
                    f"On or after {record[start]}",
                    record[start] <= record[end],
                    "Rule",
                )
        if domain == "Purchase orders" and all(
            record.get(k) for k in ("quantity", "amount", "price")
        ):
            total = Decimal(record["quantity"]) * Decimal(record["price"])
            check(
                i,
                "Consistency",
                "Line total",
                "amount",
                record["amount"],
                f"{total} ± 0.01",
                abs(total - Decimal(record["amount"])) <= Decimal(".01"),
            )
        for field in ("price", "pack_price", "quantity"):
            val = numeric(record.get(field))
            if val is None or val <= 0:
                continue
            peer = peers(record, field, domain)
            if peer:
                comparisons[(field, peer)].append((i, val))
            else:
                skipped["Missing comparable units, currency or category"] += 1
            if field == "price" and domain == "Products" and peer and key in previous:
                past = previous[key]
                before = numeric(past.get(field))
                if before and before > 0 and peers(past, field, domain) == peer:
                    check(
                        i,
                        None,
                        "Price change",
                        field,
                        val,
                        f"{before / cfg.price_factor:.2f} to {before * cfg.price_factor:.2f}",
                        before / cfg.price_factor <= val <= before * cfg.price_factor,
                        "Previous version",
                        group=" / ".join(peer),
                        previous=before,
                        action="Verify pricing and pack changes.",
                    )
    # Run vectorised schema checks only on applicable, parseable numeric cells.
    for field in sorted(NUMERIC.intersection(mapping)):
        values = pd.Series([numeric(r.get(field)) for r in clean], dtype="float64").dropna()
        if values.empty:
            continue
        positive = field in ("price", "pack_price", "pack_size")
        validator = pa.SeriesSchema(float, checks=pa.Check.gt(0) if positive else pa.Check.ge(0))
        bad = set()
        try:
            validator.validate(values, lazy=True)
        except pa.errors.SchemaErrors as exc:
            bad = set(exc.failure_cases["index"].tolist())
        for idx, val in values.items():
            rule = (
                "Positive pack size"
                if field == "pack_size"
                else "Positive price"
                if positive
                else "Non-negative quantity"
                if field == "quantity"
                else "Non-negative amount"
            )
            check(
                idx,
                "Validity",
                rule,
                field,
                val,
                "> 0" if positive else "≥ 0",
                idx not in bad,
                "Rule",
            )
    with stage("Anomaly detection", len(rows)) as event:
        for (field, group), items in comparisons.items():
            if len(items) < cfg.min_group:
                skipped["Peer group too small"] += len(items)
                continue
            values = np.array([v for _, v in items])
            lo, hi, method = bounds(values)
            # Isolation Forest is corroborating evidence, never a forced outlier quota.
            scores = None
            if len(items) >= 100 and len(np.unique(values)) >= 10:
                from sklearn.ensemble import IsolationForest

                scores = (
                    IsolationForest(n_estimators=40, random_state=42, n_jobs=1)
                    .fit(values[:, None])
                    .decision_function(values[:, None])
                )
            for j, (idx, val) in enumerate(items):
                check(
                    idx,
                    None,
                    "Statistical outlier",
                    field,
                    val,
                    f"{lo:.3g} to {hi:.3g}",
                    lo <= val <= hi,
                    method,
                    lower=lo,
                    upper=hi,
                    group=" / ".join(group),
                    peers=len(items),
                    isolation_score=round(float(scores[j]), 4) if scores is not None else None,
                    action="Check the source, currency, package size and unit before correcting.",
                )
        if skipped["Peer group too small"]:
            warn(event, "Small sample")
            event["summary"] = (
                f"{skipped['Peer group too small']} comparisons lacked enough peers."
            )
    with stage("Scoring", len(rows)):
        dims = {}
        for name, c in metrics.items():
            dims[name] = {
                "checks": c["checks"],
                "failures": c["failures"],
                "weight": cfg.weights[name],
                "score": round(100 * (1 - c["failures"] / c["checks"]), 4)
                if c["checks"]
                else None,
            }
        applicable = [v for v in dims.values() if v["score"] is not None]
        denominator = sum(v["weight"] for v in applicable)
        score = (
            round(sum(v["score"] * v["weight"] for v in applicable) / denominator, 2)
            if denominator
            else None
        )
        # Only complete, unambiguous keys can establish equivalent populations.
        population = None
        if len(seen) == len(rows):
            population = hashlib.sha256(json.dumps(sorted(seen)).encode()).hexdigest()
        summary = {
            "population": population,
            "score": score,
            "dimensions": dims,
            "weight_sum": denominator,
            "total": len(rows),
            "issue_count": len(issues),
            "affected": len({v["index"] for v in issues}),
            "severity": dict(Counter(v["severity"] for v in issues)),
            "anomalies": dict(anomalies),
            "insufficient": dict(skipped),
        }
        return summary, profile(headers, rows, mapping, clean, invalid), issues
