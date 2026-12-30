"""Offline product retrieval and pair evidence. No labels or writes here."""

import os
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
from rapidfuzz import fuzz, process
from sklearn.feature_extraction.text import TfidfVectorizer

MODEL_DIR = Path(
    os.getenv("MATCH_MODELS", Path(__file__).resolve().parents[2] / "data/models/minilm")
)
ALIASES = {
    "hewlett packard": "hp",
    "hewlett-packard": "hp",
    "h p": "hp",
    "sony corporation": "sony",
    "gigabytes": "gb",
    "gigabyte": "gb",
    "megabytes": "mb",
    "terabytes": "tb",
    "inches": "inch",
    "kilograms": "kg",
    "litres": "l",
}
CAP = re.compile(r"\b(\d+(?:\.\d+)?)\s*(gb|tb|mb|kg|ml|l|inch|mm|cm|hz|w)\b")
CODE = re.compile(r"\b(?=[a-z0-9-]*[a-z])(?=[a-z0-9-]*\d)[a-z0-9]+(?:-[a-z0-9]+)*\b")
FEATURES = [
    "jaccard",
    "sort",
    "set",
    "tfidf",
    "semantic",
    "brand",
    "manufacturer",
    "model",
    "conflict",
    "description",
    "price_gap",
    "capacity",
    "capacity_conflict",
    "unit",
    "unit_conflict",
    "missing_price",
    "missing_model",
    "missing_description",
    "missing_maker",
]


def normal(s):
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = re.sub(r"[^\w.-]|_", " ", s)
    s = " ".join(s.split())
    for k, v in ALIASES.items():
        if k in s:
            s = re.sub(r"\b" + k + r"\b", v, s)
    return CAP.sub(r"\1\2", s)


def product(raw):
    name = normal(raw["name"][:512])
    maker = normal((raw.get("manufacturer") or "")[:100])
    brand = (maker or name).split()
    models = {x.replace("-", "") for x in CODE.findall(CAP.sub(" ", name)) if len(x) >= 4}

    def amount(v):
        try:
            x = float(v)
            return x if 0 < x < 1e30 else None
        except (TypeError, ValueError):
            return None

    return {
        "raw": raw,
        "name": name,
        "tokens": set(re.findall("[a-z0-9]+", name)),
        "brand": brand[0] if brand else "",
        "maker": maker,
        "model": models,
        "capacity": set(CAP.findall(name)),
        "unit": normal(raw.get("unit")),
        "desc": normal((raw.get("description") or "")[:500]),
        "price": amount(raw.get("price")),
    }


@lru_cache(maxsize=2)
def encoder(path):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(path.parent / "tokenizer.json"))
    from tokenizers import Padding, Truncation

    tok.padding = Padding()
    tok.truncation = Truncation(max_length=64)
    tok = tok.compile()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    return tok, ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


def embeddings(names, path):
    tok, session = encoder(path)
    chunks = []
    for i in range(0, len(names), 32):
        batch = tok.encode_batch(names[i : i + 32])
        ids = np.array([t.ids for t in batch], dtype=np.int64)
        mask = np.array([t.attention_mask for t in batch], dtype=np.int64)
        data = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        hidden = session.run(None, {x.name: data[x.name] for x in session.get_inputs()})[0]
        pooled = (hidden * mask[:, :, None]).sum(1)
        chunks.append(pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9))
    return np.vstack(chunks).astype(np.float32)


def vector_top(db, vectors, queries, k):
    # Session-local, isolated to this comparison. No permanent embedding writes.
    from sqlalchemy import text

    db.execute(
        text("CREATE TEMP TABLE sg_neighbours(idx int, embedding vector(384)) ON COMMIT DROP")
    )
    db.execute(
        text("INSERT INTO sg_neighbours VALUES (:i,cast(:v AS vector))"),
        [{"i": i, "v": str(v.tolist())} for i, v in enumerate(vectors)],
    )
    if len(vectors) > 1500:
        db.execute(text("CREATE INDEX ON sg_neighbours USING hnsw(embedding vector_cosine_ops)"))
    sql = text("SELECT idx FROM sg_neighbours ORDER BY embedding <=> cast(:v AS vector) LIMIT :k")
    result = [list(db.scalars(sql, {"v": str(v.tolist()), "k": k})) for v in queries]
    db.execute(text("DROP TABLE pg_temp.sg_neighbours"))
    return result


def overlap(a, b):
    return len(a & b) / max(len(a | b), 1)


def features(a, b, jac, tf, sem):
    def eq(k):
        return bool(a[k] and a[k] == b[k])

    def both(k):
        return bool(a[k] and b[k])

    model = bool(a["model"] & b["model"])
    cap = bool(a["capacity"] & b["capacity"])
    price = (
        both("price")
        and a["raw"].get("currency") == b["raw"].get("currency")
        and bool(a["raw"].get("currency"))
    )
    return [
        float(v)
        for v in [
            jac,
            fuzz.token_sort_ratio(a["name"], b["name"]) / 100,
            fuzz.token_set_ratio(a["name"], b["name"]) / 100,
            tf,
            sem,
            eq("brand"),
            eq("maker"),
            model,
            both("model") and not model,
            overlap(set(a["desc"].split()), set(b["desc"].split())),
            abs(a["price"] - b["price"]) / max(a["price"], b["price"]) if price else 0,
            cap,
            both("capacity") and not cap,
            eq("unit"),
            both("unit") and not eq("unit"),
            not price,
            not both("model"),
            not both("desc"),
            not both("maker"),
        ]
    ]


def heuristic(x):
    j, s, t, c, e, b, _, m, conf, d, p, cap, cc, _, uc = x[:15]
    return max(
        0,
        min(
            1,
            0.19 * j
            + 0.15 * s
            + 0.12 * t
            + 0.21 * c
            + 0.16 * e
            + 0.08 * b
            + 0.34 * m
            + 0.07 * d
            + 0.06 * cap
            - 0.16 * conf
            - 0.14 * cc
            - 0.1 * uc
            - 0.1 * p,
        ),
    )


def retrieve(left, right, tfidf, vectors=None, db=None, k=20):
    names = [r["name"] for r in right]
    matrix = tfidf.transform(names)
    lhs = tfidf.transform([a["name"] for a in left])
    blocks = defaultdict(set)
    for i, b in enumerate(right):
        for token in b["tokens"] | b["model"]:
            blocks[token].add(i)
    semantic = None
    if vectors is not None:
        u, v = vectors
        if db is not None:
            semantic = vector_top(db, v, u, k)
    for i, a in enumerate(left):
        tf = (lhs[i] @ matrix.T).toarray()[0]
        sem = np.einsum("ij,j->i", v, u[i]) if vectors is not None else np.zeros(len(right))
        idx = (
            set(range(len(right))) if len(right) <= 1500 else set(np.argsort(-tf)[:100].tolist())
        )
        if len(right) > 1500:
            for key in a["model"] | a["tokens"]:
                if len(blocks[key]) <= 150 or key in a["model"]:
                    idx.update(blocks[key])
        jac = {j: overlap(a["tokens"], right[j]["tokens"]) for j in sorted(idx)}
        ranks = {
            "Jaccard": sorted(jac, key=jac.get, reverse=True)[:k],
            "TF-IDF": np.argsort(-tf, kind="stable")[:k].tolist(),
            "RapidFuzz": [
                j
                for _, _, j in process.extract(
                    a["name"], {j: names[j] for j in jac}, scorer=fuzz.token_sort_ratio, limit=k
                )
            ],
            "Model": sorted(
                (j for j in jac if a["model"] & right[j]["model"]), key=lambda j: -tf[j]
            )[:k],
        }
        if vectors is not None:
            ranks["MiniLM"] = (
                semantic[i]
                if semantic is not None
                else np.argsort(-sem, kind="stable")[:k].tolist()
            )
        union = dict.fromkeys(j for rank in ranks.values() for j in rank)
        pairs = {
            j: features(
                a, right[j], jac.get(j, overlap(a["tokens"], right[j]["tokens"])), tf[j], sem[j]
            )
            for j in union
        }
        ranks["Hybrid"] = sorted(pairs, key=lambda j: -heuristic(pairs[j]))[:k]
        yield ranks, {j: pairs[j] for j in ranks["Hybrid"]}


def fit_index(products):
    return TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True).fit(
        [p["name"] or "unknown" for p in products] + ["unknown"]
    )
