"""Create an explicitly synthetic demo via the local steward API. Uses only Python's stdlib."""

import argparse
import csv
import io
import json
import os
import secrets
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

ROOT = Path(__file__).resolve().parents[1]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def upload(parts, contents):
    boundary = secrets.token_hex(16)
    fields = "".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
        for k, v in parts.items()
    )
    fields += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="synthetic.csv"'
        f"\r\nContent-Type: text/csv\r\n\r\n{contents}\r\n--{boundary}--\r\n"
    )
    return fields.encode(), "multipart/form-data; boundary=" + boundary


def fixture(site):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["sku", "name", "category", "price", "currency", "unit", "manufacturer"])
    # The same part, including power rating, appears in three fictional catalogues.
    writer.writerow(
        [
            site + "-20",
            "Motor MX20 2HP",
            "Motor",
            "" if site == "Depot" else 2400,
            "INR",
            "EA",
            "Demo Works",
        ]
    )
    if site == "Depot":
        for i in range(13):
            writer.writerow(
                [
                    f"D-{100 + i}",
                    f"Motor PX{100 + i} 2HP",
                    "Motor",
                    24000 if i == 12 else 2340 + i * 10,
                    "INR",
                    "EA",
                    "Demo Works",
                ]
            )
    return out.getvalue()


def prepare(port, password, suffix):
    client = build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(CookieJar()))
    headers = {"X-SupplyGuard": "web"}

    def call(path, data=None, file=None):
        body = None
        mime = "application/json"
        if file is not None:
            body, mime = upload(data, file)
        elif data is not None:
            body = json.dumps(data).encode()
        url = f"http://127.0.0.1:{port}/api/v1/" + path
        request = Request(url, body, {**headers, "Content-Type": mime})
        try:
            with client.open(request, timeout=180) as response:
                return json.loads(response.read() or b"null")
        except HTTPError as exc:
            raise SystemExit(
                f"{path} returned HTTP {exc.code}. Check the stack and demo credentials."
            ) from None

    profile = call("auth/login", {"email": "steward@north.example.com", "password": password})
    headers["X-CSRF-Token"] = profile["csrf"]
    try:
        sources = {s["name"]: s for s in call("sources")}
        ids = {}
        for site in ("Depot", "Branch", "Supplier"):
            name = "Synthetic " + site + suffix
            source = sources.get(name) or call("sources", {"name": name, "domain": "Products"})
            if source["domain"] != "Products":
                raise SystemExit("Source name collision. Use a different demo suffix.")
            fields = {"name": name, "source_id": source["id"]}
            contents = fixture(site)
            p = call("datasets/upload", fields, contents)
            path = "datasets/" + p["id"]
            if not p["duplicate"]:
                call(
                    path + "/confirm-mapping",
                    {
                        **fields,
                        "mapping": json.dumps(p["mapping"]),
                        "checksum": p["checksum"],
                    },
                    contents,
                )
            version = call(path)
            if version["version"] != 1 or version["checksum"] != p["checksum"]:
                raise SystemExit(
                    "Existing dataset has other versions. Use a different demo suffix."
                )
            ids[site] = p["id"]
        for site in ("Branch", "Depot"):
            call(
                "datasets/" + ids[site] + "/match",
                {"target": ids["Supplier"], "version": 1, "target_version": 1},
            )
        return ids
    finally:
        call("auth/logout", {})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suffix", default="", help="Use a new short label for a separate run")
    args = parser.parse_args()
    settings = dict(
        line.split("=", 1)
        for line in (ROOT / ".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    if settings.get("APP_ENV") != "development":
        raise SystemExit("Development stacks only.")
    port = int(os.environ.get("WEB_PORT") or settings["WEB_PORT"])
    password = os.environ.get("DEMO_PASSWORD") or settings["DEMO_PASSWORD"]
    print(json.dumps(prepare(port, password, " " + args.suffix if args.suffix else "")))
