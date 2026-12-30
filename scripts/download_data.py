"""Prepare verified public files. Labels live outside the web container."""

import argparse
import csv
import hashlib
import io
import json
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1] / "data"
PUBLIC = ROOT / "raw"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def download(url, checksum, local):
    if local:
        data = local.read_bytes()
    else:
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "download"
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--proto",
                    "=https",
                    "--retry",
                    "2",
                    "--max-time",
                    "180",
                    url,
                    "-o",
                    str(dest),
                ],
                check=True,
            )
            data = dest.read_bytes()
    if sha(data) != checksum:
        raise ValueError(
            "Mirror changed. Verify the new release before updating the pinned digest."
        )
    return data


def prepare(cache=None):
    stamp = datetime.now(UTC).isoformat()
    manifest = {}

    def save(name, data, url, count, columns, expected, labels=False):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            text = data.decode("cp1252")
        reader = csv.reader(io.StringIO(text, newline=""))
        headers = next(reader)
        if len(headers) != columns or not set(expected) <= set(headers):
            raise ValueError(f"Unexpected columns in {name}")
        rows = list(reader)
        if len(rows) != count or any(len(r) != columns for r in rows):
            raise ValueError(f"Unexpected records in {name}: {len(rows)}")
        folder = ROOT / "labels" if labels else PUBLIC
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        manifest[name] = {
            "url": url,
            "sha256": sha(data),
            "rows": count,
            "columns": headers,
            "prepared_at": stamp,
            "method": "cache" if cache else "download",
        }
        print(name, count, sha(data))

    url = "https://codeload.github.com/dchud/ddbench/zip/refs/heads/master"
    archive = download(
        url,
        "949f7eeaf62c1459f0be6c4f6baafe0dbb78d10c14428ca6d630ead566a0e1c2",
        cache / "dd.zip" if cache else None,
    )
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        # Read only exact, fixed names. Never use archive paths as filesystem targets.
        for name, count, cols in [
            ("Abt.csv", 1081, 4),
            ("Buy.csv", 1092, 5),
            ("abt_buy_perfectMapping.csv", 1097, 2),
        ]:
            info = z.getinfo("ddbench-master/data/abt-buy/" + name)
            if info.file_size > 10_000_000:
                raise ValueError("Unexpected archive size")
            save(
                name,
                z.read(info),
                url,
                count,
                cols,
                ["idAbt", "idBuy"]
                if cols == 2
                else ["id", "name", "description", "price"],
                cols == 2,
            )
    url = "https://raw.githubusercontent.com/MSadriAghdam/Supply-Chain-Prediction_Neural-Network-ML/main/SCMS_Delivery_History_Dataset.csv"
    data = download(
        url,
        "918b992dd3e8d4b64d2a727b2c4ea607603d0c58f19484e73f7b78528c6a8673",
        cache / "scms.csv" if cache else None,
    )
    save(
        "SCMS.csv",
        data,
        url,
        10324,
        33,
        [
            "ID",
            "Vendor",
            "Country",
            "Scheduled Delivery Date",
            "Delivered to Client Date",
        ],
    )
    (PUBLIC / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cache", type=Path, help="Folder with pinned dd.zip and scms.csv"
    )
    prepare(parser.parse_args().cache)
