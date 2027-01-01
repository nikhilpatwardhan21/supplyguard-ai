"""Conservative offline intent parser and typed plans. No free SQL input."""

import os
import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.glossary import PRODUCT, SHIP, metrics, search

CAP = min(100, max(1, int(os.getenv("MAX_QUERY_ROWS", "100"))))


class Guidance(Exception):
    def __init__(self, message, state="clarify"):
        self.state = state
        super().__init__(message)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    metric: str
    group: str = ""
    filters: dict[str, str] = Field(default_factory=dict, max_length=4)
    start: date | None = None
    end: date | None = None
    minimum: int | None = Field(None, ge=0, le=100000000)
    above: float | None = Field(None, ge=0, le=1)
    sort: Literal["asc", "desc"] = "desc"
    limit: int = Field(default=CAP, ge=1, le=CAP)

    @model_validator(mode="after")
    def valid(self):
        m = metrics.get(self.metric)
        if not m or self.group and self.group not in m.dimensions:
            raise ValueError("Invalid dimension")
        if any(
            k not in m.dimensions or k == "month" or not v or len(v) > 100
            for k, v in self.filters.items()
        ):
            raise ValueError("Invalid filter")
        if (
            bool(self.start) != bool(self.end)
            or self.start
            and (self.end <= self.start or m.view == PRODUCT)
        ):
            raise ValueError("Invalid period")
        if (
            self.minimum is not None
            and m.view != SHIP
            or self.above is not None
            and self.metric != "late_delivery_rate"
        ):
            raise ValueError("Invalid threshold")
        if self.metric == "affected_inventory_value" and (
            self.group not in ("", "dataset", "system")
            or set(self.filters) - {"dataset", "system"}
        ):
            raise ValueError("Unsupported grouping")
        return self

    @property
    def groups(self):
        return list(dict.fromkeys(x for x in (self.group, metrics[self.metric].currency) if x))

    def context(self):
        return {
            **self.model_dump(mode="json"),
            "dataset": metrics[self.metric].view,
            "chart": "bar" if self.groups else "table",
        }


def period(q):
    if match := re.search(r"\b(\d{4}-\d\d-\d\d) (?:to|through|and) (\d{4}-\d\d-\d\d)\b", q):
        return date.fromisoformat(match[1]), date.fromisoformat(match[2]) + timedelta(days=1)
    if re.search(r"\d{4}-\d\d-\d\d", q) or len(re.findall(r"\b(?:19|20)\d\d", q)) > 1:
        raise Guidance("Specify a range with two ISO dates separated by 'to'.")
    if match := re.search(r"\b((?:19|20)\d\d)(?:-(\d\d))?\b", q):
        year = int(match[1])
        if match[2]:
            month = int(match[2])
            return date(year, month, 1), date(year + month // 12, month % 12 + 1, 1)
        return date(year, 1, 1), date(year + 1, 1, 1)
    if "last month" in q:
        end = date.today().replace(day=1)
        return (end - timedelta(days=1)).replace(day=1), end
    if "last year" in q:
        return date(date.today().year - 1, 1, 1), date(date.today().year, 1, 1)
    if re.search(r"\b(last|yesterday|this|since|quarter|today|week|recent)\b", q):
        raise Guidance("Specify YYYY, YYYY-MM or two ISO dates separated by ‘to’.")
    return None, None


def interpret(question, previous=None):
    q = " ".join(question.lower().replace("on-time", "on time").split()).rstrip("?.")
    if re.search(
        r";|--|/\*|\b(sql|select|update|delete|drop|alter|insert|union|grant|execute|ignore|pg_\w+|sessions?|credentials?|passwords?|users?|other tenants?|other organi[sz]ations?|audit_events|private|across tenants)\b",
        q,
    ):
        raise Guidance("Only your workspace’s approved business metrics are available.", "denied")
    if re.search(
        r"\b(profits?|savings|revenue|forecast|predict|salary|margin|median|carbon|discounts?|tax)\w*",
        q,
    ):
        raise Guidance("That measure is unavailable in the approved views.", "unavailable")
    filters = {}
    for key, value in re.findall(
        r'\b(vendor|country|mode|product group|manufacturer|supplier|dataset|system|currency|domain|severity|rule|state)\s*(?:=|is)?\s*"([^"]+)"',
        q,
    ):
        filters[key.replace(" ", "_")] = value
    if q.count('"') != 2 * len(filters) or q.count("=") > len(filters) + q.count(">="):
        raise Guidance('Use one quoted value per filter, such as country="India".')
    q = re.sub(r'"[^"]*"', "", q)
    if (
        '"' in q
        or re.search(r"\b(?:for|in|from|where)\s+[a-z]+", q)
        and not re.search(
            r"\b(?:for|in|from) (?:last|each|the|vendor|country|mode|supplier|dataset|system|health|products?|[a-z]+ date)\b",
            q,
        )
    ):
        raise Guidance('Use quoted filters such as country="India" or specify a year.')
    hits = search(q)
    data = {}
    if q in ("shipments", "deliveries", "late", "duplicates", "quality", "products"):
        raise Guidance("Specify a measure such as late delivery rate or confirmed duplicates.")
    if hits:
        if re.search(r"\b(orders shipped|promised|dispatch|arrival time)\b", q):
            raise Guidance(
                "Which measure do you mean? Try eligible shipment count or late delivery rate by vendor."
            )
        data["metric"] = hits[0]
        if len({metrics[h].view for h in hits}) > 1 or (
            " and " in q
            and len(hits) > 1
            and not (set(hits) <= {"late_delivery_rate", "shipment_count", "late_deliveries"})
        ):
            raise Guidance("Please ask about one metric at a time.")
    elif previous and re.search(r"\b(break|by|top|previous period|bottom|instead)\b", q):
        data = previous.model_dump()
    elif "duplicate" in q or "late" in q or "shipment" in q:
        raise Guidance(
            "Specify candidate or confirmed duplicates, eligible shipments or a late delivery rate."
        )
    else:
        raise Guidance("No matching metric. Try the examples or glossary.", "unavailable")
    m = metrics[data["metric"]]
    if "supplier issues" in q or "supplier quality issues" in q:
        filters["domain"] = "suppliers"
    if m.currency == "freight_currency" and "currency" in filters:
        filters["freight_currency"] = filters.pop("currency")
    data["filters"] = {**data.get("filters", {}), **filters}
    match = re.search(
        r"\b(?:by|per|each|across)\s+(?:the )?(product group|source system|shipment mode|[a-z_]+)",
        q,
    )
    if match:
        key = match[1].removesuffix("s").replace(" ", "_")
        data["group"] = {
            "source_system": "system",
            "source": "system",
            "shipment_mode": "mode",
            "currency": m.currency or "currency",
        }.get(key, key)
    elif re.search(r"\bwhich (?:sources|systems)\b", q):
        data["group"] = "system"
    elif "monthly" in q:
        data["group"] = "month"
    elif re.search(r"\bvendors\b", q):
        data["group"] = "vendor"
    elif "rule" in q and "=" not in q:
        data["group"] = "rule"
    elif "supplier issues" in q:
        data["group"] = "supplier"
    if "monthly" in q and data.get("group") != "month":
        raise Guidance("Use a single grouping, such as monthly spend or spend by supplier.")
    if data.get("group") == "month":
        data["sort"] = "asc"
    if match := re.search(r"\b(top|bottom|highest|lowest)(?:\s+(\d+|five|ten|three))?\b", q):
        data["sort"] = "desc" if match[1] in ("top", "highest") else "asc"
        data["limit"] = {"five": 5, "ten": 10, "three": 3}.get(
            match[2], int(match[2]) if match[2] and match[2].isdigit() else 1
        )
        if not data.get("group"):
            raise Guidance("What should I rank? Try ‘top five by vendor’.")
    if match := re.search(r"(?:at least|>=)\s*(\d+) (?:eligible )?shipments", q):
        data["minimum"] = int(match[1])
    if match := re.search(r"(?:more than|over|above|>)\s*(\d+(?:\.\d+)?)\s*%", q):
        data["above"] = float(match[1]) / 100
    if ("%" in q and "above" not in data) or re.search(
        r"\b(under|below|less than|more than \d+ shipments|at most)\b", q
    ):
        raise Guidance("Use ‘at least N shipments’ or ‘more than N% late deliveries’.")
    start, end = period(q)
    if start:
        data.update(start=start, end=end)
    if "previous period" in q:
        if not data.get("start"):
            raise Guidance("Choose a dated result first, for example monthly spend in 2024.")
        a, b = data["start"], data["end"]
        data["end"] = a
        if a.day == b.day == 1 and a.month == b.month and b.year == a.year + 1:
            data["start"] = a.replace(year=a.year - 1)
        elif a.day == b.day == 1 and (b - a).days <= 31:
            data["start"] = (a - timedelta(days=1)).replace(day=1)
        else:
            data["start"] = a - (b - a)
    if (
        "at least" in q
        and data.get("minimum") is None
        or "more than" in q
        and data.get("above") is None
    ):
        raise Guidance("Specify a minimum shipment count or a late rate threshold.")
    return Plan(**data)
