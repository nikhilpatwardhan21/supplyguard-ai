"""Explicit one-time fetch of pinned CPU model files. No user records leave the machine."""

import hashlib
import tempfile
from pathlib import Path
from urllib.request import urlopen

REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
BASE = (
    f"https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/{REVISION}/"
)
FILES = {
    "tokenizer.json": (
        "tokenizer.json",
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    ),
    "quant.onnx": (
        "onnx/model_quint8_avx2.onnx",
        "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
    ),
}


def main():
    folder = Path(__file__).resolve().parents[1] / "data/models/minilm"
    folder.mkdir(exist_ok=True, parents=True)
    for name, (remote, digest) in FILES.items():
        target = folder / name
        if (
            not target.is_file()
            or hashlib.sha256(target.read_bytes()).hexdigest() != digest
        ):
            with urlopen(BASE + remote + "?download=true", timeout=180) as response:
                data = response.read(32 * 1024**2)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Unexpected content for {name}")
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
                f.write(data)
            Path(f.name).replace(target)
            target.chmod(0o644)
        print("Verified", name)


if __name__ == "__main__":
    main()
