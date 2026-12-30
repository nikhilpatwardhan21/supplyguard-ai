"""Parse untrusted tables, then validate explicit canonical mappings."""

import csv
import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import PurePosixPath

from fastapi import HTTPException
from openpyxl import load_workbook

DOMAINS = {
    "Products": ("sku name", "description manufacturer price currency supplier_id unit source"),
    "Suppliers": ("supplier_name", "supplier_id email country source"),
    "Inventory": ("warehouse sku quantity unit", "source"),
    "Purchase orders": (
        "order_id sku quantity",
        "supplier_id order_date unit amount currency source",
    ),
    "Shipments": (
        "line_id vendor",
        "shipment_id order_id country mode scheduled delivered product_group description quantity amount pack_price price freight site currency source",
    ),
}
ALIASES = {
    "sku": "id|productid|productcode|itemid|stockcode|productsku",
    "name": "productname|title|itemname",
    "manufacturer": "brand|maker",
    "price": "unitprice|priceusd|listprice",
    "supplier_id": "vendorid|suppliercode",
    "supplier_name": "name|vendor|supplier",
    "quantity": "qty|lineitemquantity|stock",
    "unit": "uom|unitofmeasure",
    "warehouse": "warehouseid|location",
    "order_id": "po|ponumber|poso|purchaseorderid",
    "order_date": "date",
    "amount": "lineitemvalue|total|value",
    "line_id": "id|shipmentlineid",
    "shipment_id": "asndn|shipmentnumber",
    "vendor": "supplier|suppliername",
    "mode": "shipmentmode",
    "scheduled": "scheduleddeliverydate|scheduleddate",
    "delivered": "deliveredtoclientdate|actualdeliverydate",
    "description": "itemdescription",
    "freight": "freightcostusd|freightcost",
    "site": "manufacturingsite",
    "source": "sourcesystem",
    "updated_at": "lastupdated|modifieddate",
    "pack_size": "unitofmeasureperpack",
}
MONEY = {"price", "amount", "pack_price", "freight"}
UNITS = {
    u: k
    for k, items in {
        "kg": "kg kgs kilogram kilograms",
        "g": "g gram grams",
        "ea": "ea each unit units pcs pieces pc",
        "l": "l liter litre liters litres",
        "ml": "ml milliliters",
        "m": "m meters metres",
    }.items()
    for u in items.split()
}
NULLS = {"", "n/a", "na", "null", "none", "date not captured", "pre-pq process", "tbd", "unknown"}


def fail(message):
    raise HTTPException(422, message)


def parse_csv(data):
    encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    try:
        s = data.decode(encoding)
    except UnicodeDecodeError:
        encoding = "cp1252"
        s = data.decode(encoding)
    if any(ord(c) < 32 and c not in "\t\r\n" for c in s):
        fail("Binary content is not a CSV file.")
    sep = max([",", ";", "\t", "|"], key=s.partition("\n")[0].count)
    return csv.reader(io.StringIO(s, newline=""), delimiter=sep, strict=True), encoding


def excel(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if len(z.infolist()) > 500 or sum(i.file_size for i in z.infolist()) > 80_000_000:
            fail("Workbook expands beyond the safe size limit.")
        for item in z.infolist():
            p = PurePosixPath(item.filename)
            if (
                p.is_absolute()
                or ".." in p.parts
                or item.filename.lower().endswith("vbaproject.bin")
            ):
                fail("Unsupported workbook structure.")
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        if len(wb.worksheets) != 1:
            fail("Save the intended worksheet as a single-sheet workbook.")
        sheet = wb.worksheets[0]
        if (sheet.max_column or 0) > 120 or (sheet.max_row or 0) > 100001:
            fail("Workbook exceeds the row or column limit.")
        # Read through the actual XML, even when a producer understates the used range.
        sheet.reset_dimensions()
        for row in sheet.iter_rows():
            yield [
                ""
                if c.value is None
                else c.value.isoformat()
                if isinstance(c.value, (datetime, date))
                else str(c.value)
                for c in row
            ]
    finally:
        wb.close()


def parse(data, filename):
    try:
        if filename.lower().endswith(".csv"):
            rows, encoding = parse_csv(data)
        elif filename.lower().endswith(".xlsx"):
            rows, encoding = excel(data), "XLSX"
        else:
            fail("Choose a CSV or XLSX file.")
        headers = next(rows, [])
        if (
            not 1 <= len(headers) <= 120
            or any(not h.strip() or len(h) > 160 for h in headers)
            or len({h.strip().casefold() for h in headers}) != len(headers)
        ):
            fail("Provide 1–120 unique, non-empty column names.")
        records = []
        for row in rows:
            if (
                len(records) >= 100000
                or (len(records) + 1) * len(headers) > 1500000
                or len(row) > 120
                or any(len(v) > 32767 for v in row)
            ):
                fail(
                    "Split large tables into smaller files (100,000 rows, 1.5 million cells, 32,767 characters per cell)."
                )
            # XLSX omits trailing blank cells. Missing CSV fields remain structural errors.
            if encoding == "XLSX" and len(row) < len(headers):
                row += [""] * (len(headers) - len(row))
            records.append(row)
        if not records:
            fail("The file needs a header and at least one data row.")
        return headers, records, encoding
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            422, "Cannot read this file. Check the encoding, quotes and workbook format."
        ) from exc


def schema(domain, headers):
    required, optional = [s.split() for s in DOMAINS[domain]]
    optional += ["updated_at"]
    optional += {
        "Products": ["category", "pack_size"],
        "Shipments": ["order_date", "unit", "pack_size"],
        "Purchase orders": ["price", "scheduled", "delivered"],
    }.get(domain, [])

    def key(v):
        return re.sub("[^a-z0-9]", "", v.lower())

    mapping = {}
    for field in required + optional:
        for alias in [key(field), *ALIASES.get(field, "").split("|")]:
            found = [
                h for h in headers if alias and key(h) == alias and h not in mapping.values()
            ]
            if len(found) == 1:
                mapping[field] = found[0]
                break
    return required, required + optional, mapping


def infer(values):
    sample = [v.strip() for v in values if v.strip().lower() not in NULLS]
    if not sample:
        return "empty"
    if all(re.fullmatch(r"[+-]?[0-9]+", v) for v in sample):
        return "integer"
    if all(re.fullmatch(r"[$€£₹]?[+-]?[0-9,.]+", v) for v in sample):
        return "decimal"
    if all(re.match(r"\d{1,4}[-/]\w+[-/]\d+", v) for v in sample):
        return "date"
    return "text"


def number(value):
    if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", value):
        raise ValueError("expected a number")
    return format(Decimal(value.replace(",", "")), "f")


def as_date(v):
    try:
        return datetime.fromisoformat(v).date().isoformat()
    except ValueError:
        for fmt in ("%d-%b-%y", "%d-%b-%Y", "%Y/%m/%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(v, fmt).date().isoformat()
            except ValueError:
                continue
        raise ValueError("invalid date, use YYYY-MM-DD")


def normalize(row, headers, mapping, required):
    result = {}
    errors = []
    warnings = []
    missing = 0
    if len(row) != len(headers):
        errors.append(f"Expected {len(headers)} columns, got {len(row)}")
    raw = dict(zip(headers, row))
    for field, col in mapping.items():
        val = raw.get(col, "").strip()
        if val.lower() in NULLS:
            missing += 1
            result.setdefault(field, None)
            if field in required:
                errors.append(f"{field} is required")
            continue
        try:
            if field in MONEY:
                if field == "freight" and not re.search(r"^[+$\d.-]", val):
                    warnings.append("Freight unavailable: " + val[:80])
                    result[field] = None
                    continue
                symbol = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR"}.get(val[0])
                if symbol:
                    if result.setdefault("currency", symbol) != symbol and result["currency"]:
                        raise ValueError("conflicting currency")
                    result["currency"] = symbol
                    val = val[1:].strip()
                val = number(val)
            elif field in ("quantity", "pack_size"):
                val = number(val)
            elif field in ("scheduled", "delivered", "order_date", "updated_at"):
                val = as_date(val)
            elif field == "currency":
                val = val.upper()
                if not re.fullmatch("[A-Z]{3}", val) or result.get("currency") not in (None, val):
                    raise ValueError("invalid or conflicting currency")
            elif field == "unit":
                val = UNITS.get(val.casefold(), val.casefold())
            result[field] = val
        except ValueError as exc:
            errors.append(f"{field}: {exc}")
    if "freight" in mapping and "usd" in mapping["freight"].lower():
        result["freight_currency"] = "USD"
    return result, errors, warnings, missing


def safe_csv(value):
    s = str(value)
    return (
        "'" + s
        if s.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
        or s.startswith(("\t", "\n", "\r"))
        else s
    )
