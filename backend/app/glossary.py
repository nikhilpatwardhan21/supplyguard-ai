"""Offline glossary v1. SQL fragments are source constants, never model output."""

import re
from dataclasses import dataclass

VERSION = "1.0"
PRODUCT = "product_quality"
SHIP = "supplier_performance"
FREIGHT = "shipment_summary"
SPEND = "procurement_spend"
ISSUE = "quality_issue_summary"
REVIEW = "remediation_history"
HEALTH = "dataset_health"
views = {
    PRODUCT: (
        "Products",
        "accepted product row",
        "manufacturer supplier",
        "SKU identity is exact and case sensitive.",
    ),
    SHIP: (
        "Shipments",
        "version + vendor + shipment ID",
        "vendor country mode product_group",
        "Requires an ID, one common scheduled date and all delivery dates. Uses final delivery. Scheduled dates may have changed. Exclusions include unidentified lines.",
    ),
    FREIGHT: (
        "Shipments",
        "version + vendor + shipment ID",
        "vendor country mode product_group freight_currency",
        "One distinct known charge per identified shipment. Missing, conflicting or unpriced groups are excluded from totals.",
    ),
    SPEND: (
        "Purchase orders",
        "order line",
        "supplier currency",
        "Known line amounts only. No currency conversion.",
    ),
    ISSUE: (
        "Quality",
        "latest check per current dataset, one row per issue",
        "supplier severity rule domain state",
        "Results reflect the last completed scan, which may predate edits.",
    ),
    REVIEW: (
        "Review",
        "issue investigation or model candidate pair",
        "kind state",
        "Pairs count per model on current imports. Review status can change. Issue cases include previous imports.",
    ),
    HEALTH: (
        "Quality",
        "latest run per imported version",
        "domain",
        "Unweighted average of available scores. Changes compare consecutive scans around approvals and do not prove causality.",
    ),
}

columns = {
    PRODUCT: "sku missing_price",
    SHIP: "day delay identified amount currency",
    SPEND: "day amount",
    FREIGHT: "day freight",
    ISSUE: "day first_issue affected currency",
    REVIEW: "day hours reviewed",
    HEALTH: "day position health completeness approval_delta",
}


@dataclass(frozen=True)
class Metric:
    view: str
    formula: str
    unit: str
    meaning: str
    pattern: str
    where: str = "true"
    currency: str = ""
    extra: str = ""

    @property
    def dimensions(self):
        if self.unit == "money" and self.view == ISSUE:
            return ["dataset", "system", "currency"]
        return (
            "dataset system " + views[self.view][2] + (" month" if self.view != PRODUCT else "")
        ).split()

    def definition(self):
        domain, grain, _, note = views[self.view]
        return {
            "columns": sorted(set(self.dimensions + columns[self.view].split())),
            "version": VERSION,
            "domain": domain,
            "view": self.view,
            "grain": grain,
            "definition": self.meaning,
            "calculation": self.formula,
            "condition": self.where,
            "unit": self.unit,
            "dimensions": self.dimensions,
            "filters": [x for x in self.dimensions if x != "month"]
            + (["day"] if "month" in self.dimensions else []),
            "limitations": note
            + " Missing groups are shown as null. Undefined ratios and empty averages or sums stay null.",
        }


open_states = "state NOT IN ('Approved','Distinct','Rejected')"
pair = "kind='pair'"
metrics = {
    "distinct_products": Metric(
        PRODUCT,
        "count(distinct sku)",
        "SKUs",
        "Unique non-null product codes.",
        r"(?:distinct|unique) (?:products?|skus?)",
    ),
    "missing_price_rate": Metric(
        PRODUCT,
        "avg(missing_price::int)",
        "ratio",
        "Fraction of rows without a price.",
        r"missing price|without prices?|prices? missing",
        extra="count(*) AS products, count(*) FILTER(WHERE missing_price) AS missing",
    ),
    "products": Metric(
        PRODUCT,
        "count(*)",
        "rows",
        "All accepted product records in current imports.",
        r"products?(?! group)|catalogue size|skus?",
    ),
    "confirmed_duplicates": Metric(
        REVIEW,
        "count(*)",
        "pairs",
        "Approved product matches.",
        r"(?:confirmed|approved|merged) (?:duplicates?|matches|pairs)",
        pair + " AND state='Approved'",
    ),
    "unresolved_duplicates": Metric(
        REVIEW,
        "count(*)",
        "pairs",
        "Candidate pairs awaiting a final decision.",
        r"(?:open|pending|unresolved) (?:duplicates?|matches?)|duplicates? (?:pending|unresolved)",
        pair + " AND " + open_states,
    ),
    "candidate_duplicates": Metric(
        REVIEW,
        "count(*)",
        "pairs",
        "All proposed pairs, including reviewed pairs.",
        r"candidates?|possible duplicates?|potential duplicates?",
        pair,
    ),
    "approved_corrections": Metric(
        REVIEW,
        "count(*)",
        "cases",
        "Currently approved issue corrections, excluding reversals.",
        r"approved (?:corrections?|fixes?)",
        "kind='issue' AND state='Approved'",
    ),
    "resolution_time": Metric(
        REVIEW,
        "avg(hours)",
        "hours",
        "Mean investigation start to last update for resolved cases.",
        r"resolution time|time to resolve|hours to resolve",
        "hours IS NOT NULL",
    ),
    "manual_review_rate": Metric(
        REVIEW,
        "avg(reviewed::int)",
        "ratio",
        "Share of candidates with an investigation opened.",
        r"manual review|review rate",
        pair,
        "",
        "count(*) AS pairs, count(*) FILTER(WHERE reviewed) AS investigated",
    ),
    "unresolved_issues": Metric(
        ISSUE,
        "count(*)",
        "issues",
        "Latest issues without a final decision.",
        r"issues?|rule failures?|failed rules?|violations?",
        open_states,
    ),
    "completeness": Metric(
        HEALTH,
        "avg(completeness)",
        "points",
        "Mean completeness score out of 100.",
        r"completeness",
        "position=1",
    ),
    "score_change": Metric(
        HEALTH,
        "avg(approval_delta)",
        "points",
        "Mean score difference after an approval on the same version.",
        r"score changes?|change in (?:health )?score|score after approval",
        "position=1",
    ),
    "health_score": Metric(
        HEALTH,
        "avg(health)",
        "points",
        "Mean data health score out of 100.",
        r"health|quality score",
        "position=1",
    ),
    "freight": Metric(
        FREIGHT,
        "sum(freight)",
        "money",
        "Known freight once per shipment, grouped by charge currency.",
        r"freight|shipping costs?",
        "true",
        "freight_currency",
        "count(*) FILTER(WHERE freight IS NULL) AS excluded",
    ),
    "spend": Metric(
        SPEND,
        "sum(amount)",
        "money",
        "Order line spend by currency and order date.",
        r"spend|procurement expenditure|purchase value",
        "true",
        "currency",
        "count(*) FILTER(WHERE amount IS NULL OR currency IS NULL) AS excluded",
    ),
    "late_value": Metric(
        SHIP,
        "sum(amount)",
        "money",
        "Line value of late shipments with all amounts and one known currency.",
        r"late (?:shipment |delivery )?value|value of late",
        "delay>0",
        "currency",
        "count(*) FILTER(WHERE amount IS NULL OR currency IS NULL) AS excluded",
    ),
    "on_time_rate": Metric(
        SHIP,
        "count(*) FILTER(WHERE delay<=0)::numeric/nullif(count(delay),0)",
        "ratio",
        "Delivered by scheduled date divided by eligible shipments.",
        r"on time|punctual",
    ),
    "average_delay": Metric(
        SHIP,
        "avg(greatest(delay,0)) FILTER(WHERE delay IS NOT NULL)",
        "days",
        "Mean days late, counting early or on-time as zero.",
        r"delay|delays|days late",
    ),
    "late_delivery_rate": Metric(
        SHIP,
        "count(*) FILTER(WHERE delay>0)::numeric/nullif(count(delay),0)",
        "ratio",
        "Late divided by eligible shipments.",
        r"late (?:delivery |deliveries |shipment |shipments )?(?:rates?|percentage|share)|percentage.*late|percent.*late|%.*late|share.*late|rate of late|late ratio",
    ),
    "late_deliveries": Metric(
        SHIP,
        "count(*) FILTER(WHERE delay>0)",
        "shipments",
        "Eligible shipments delivered after schedule.",
        r"late deliveries|late shipments|delivered late",
    ),
    "shipment_count": Metric(
        SHIP,
        "count(delay)",
        "shipments",
        "Identified shipments with usable dates.",
        r"shipments?|deliveries",
    ),
    "affected_inventory_value": Metric(
        ISSUE,
        "sum(affected)",
        "money",
        "Stock quantity times a unique same-unit SKU price, counted once per flagged inventory row.",
        r"affected inventory|inventory value",
        "domain='Inventory' AND first_issue",
        "currency",
        "count(*) FILTER(WHERE affected IS NULL) AS excluded",
    ),
}


def search(question):
    return [k for k, m in metrics.items() if re.search(r"\b(?:" + m.pattern + r")\b", question)]
