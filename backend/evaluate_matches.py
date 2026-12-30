"""Offline comparison of retrieval and pair classification on Abt–Buy."""

import json
import random
from pathlib import Path
from time import perf_counter

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    precision_recall_curve,
)

from app.db import engine
from app.matching import FEATURES, MODEL_DIR, embeddings, fit_index, heuristic, product, retrieve
from app.tabular import parse

ROOT = Path(__file__).resolve().parents[1]
SEED = 42


def split(ids, links):
    parents = {p: p for p in ids}

    def root(p):
        while parents[p] != p:
            parents[p] = parents[parents[p]]
            p = parents[p]
        return p

    for a, b in sorted(links):
        parents[root("L" + a)] = root("R" + b)
    groups = sorted({root(p) for p in ids})
    random.Random(SEED).shuffle(groups)
    group = {
        g: (
            "train"
            if i < 0.6 * len(groups)
            else "validation"
            if i < 0.8 * len(groups)
            else "test"
        )
        for i, g in enumerate(groups)
    }
    return {p: group[root(p)] for p in ids}


def load(name):
    headers, rows, _ = parse((ROOT / "data/raw" / name).read_bytes(), name)
    result = {}
    for row in rows:
        record = dict(zip(headers, row))
        record["sku"] = record["id"]
        record["currency"] = "USD"
        result[record["id"]] = product(record)
    return result


def sample(left, right, links, ids, part, index, vec, db):
    start = perf_counter()
    a = [x for x in left if ids["L" + x] == part]
    b = [x for x in right if ids["R" + x] == part]
    truth = {(x, y) for x, y in links if x in set(a)}
    assert all(y in b for _, y in truth)
    ranks_total = {}
    rng = random.Random(SEED)
    pairs = []
    X = []
    vectors = (np.stack([vec["L" + x] for x in a]), np.stack([vec["R" + y] for y in b]))
    results = retrieve([left[x] for x in a], [right[y] for y in b], index, vectors, db)
    for i, (ranks, features) in enumerate(results):
        for method, rank in ranks.items():
            for k in [1, 5, 10, 20]:
                counts = ranks_total.setdefault(method, {})
                counts[k] = counts.get(k, 0) + sum((a[i], b[j]) in truth for j in rank[:k])
        for j, f in features.items():
            pairs.append((a[i], b[j]))
            X.append(f)
        if part == "train":
            from app.matching import features as featurize
            from app.matching import overlap

            for j in rng.sample(range(len(b)), 3):
                if j in features or (a[i], b[j]) in truth:
                    continue
                p, q = left[a[i]], right[b[j]]
                c = index.transform([p["name"], q["name"]])
                X.append(
                    featurize(
                        p,
                        q,
                        overlap(p["tokens"], q["tokens"]),
                        float(c[0].multiply(c[1]).sum()),
                        float(vectors[0][i] @ vectors[1][j]),
                    )
                )
                pairs.append((a[i], b[j]))
    report = {
        "left": len(a),
        "right": len(b),
        "links": len(truth),
        "hits": ranks_total,
        "seconds": round(perf_counter() - start, 3),
        "missing": sorted(truth - set(pairs))[:5],
    }
    print(part, report, flush=True)
    return np.asarray(X), np.array([int(p in truth) for p in pairs]), pairs, report


def tune(y, s):
    p, r, t = precision_recall_curve(y, s)
    best = t[np.argmax((2 * p * r / (p + r + 1e-12))[:-1])]
    strong = max(best, min((v for v, prec in zip(t, p) if prec >= 0.98), default=1.01))
    review = min(best, max((v for v, rec in zip(t, r) if rec >= 0.98), default=0))
    return [float(review), float(best), float(strong)]


def assess(y, pairs, report, s, thresholds, elapsed):
    low, cut, high = thresholds
    pred = s >= cut
    tn, fp, fn, tp = map(int, confusion_matrix(y, pred, labels=[0, 1]).ravel())
    actual = report["links"]
    strong = s >= high
    return {
        "thresholds": thresholds,
        "pairs": len(y),
        "tn_fp_fn_tp": [tn, fp, fn, tp],
        "precision": tp / max(1, tp + fp),
        "candidate_recall": tp / max(1, tp + fn),
        "end_recall": tp / actual,
        "end_f1": 2 * tp / (actual + tp + fp),
        "candidate_f1": 2 * tp / (tp * 2 + fp + fn),
        "average_precision": average_precision_score(y, s),
        "brier": brier_score_loss(y, s),
        "strong": int(strong.sum()),
        "strong_false": int(sum(strong & (y == 0))),
        "review_rate": float(np.mean((s >= low) & (s < high))),
        "ms": elapsed,
        "false_positive": [pair for pair, error in zip(pairs, pred & (y == 0)) if error][:3],
        "false_negative": [pair for pair, error in zip(pairs, ~pred & (y == 1)) if error][:3],
    }


def main():
    left, right = load("Abt.csv"), load("Buy.csv")
    links = set(
        map(
            tuple,
            parse((ROOT / "data/labels/abt_buy_perfectMapping.csv").read_bytes(), "labels.csv")[
                1
            ],
        )
    )
    all_items = {"L" + x: p for x, p in left.items()} | {"R" + x: p for x, p in right.items()}
    ids = split(all_items, links)
    out = ROOT / "artifacts/evaluation"
    out.mkdir(exist_ok=True, parents=True)
    (out / "split.json").write_text(json.dumps({"seed": SEED, "ids": ids}, sort_keys=True))
    index = fit_index([p for x, p in all_items.items() if ids[x] == "train"])
    start = perf_counter()
    vec = dict(
        zip(
            all_items,
            embeddings([p["name"] for p in all_items.values()], MODEL_DIR / "quant.onnx"),
        )
    )
    result = {"seed": SEED, "encoder_seconds": perf_counter() - start}
    with engine().begin() as db:

        def get(part):
            x, y, p, r = sample(left, right, links, ids, part, index, vec, db)
            result[part] = r
            return x, y, p

        x, y, _ = get("train")
        models = {
            "heuristic": None,
            "logistic": LogisticRegression(class_weight="balanced", max_iter=1000).fit(x, y),
            "forest": RandomForestClassifier(
                n_estimators=120, min_samples_leaf=2, class_weight="balanced", random_state=SEED
            ).fit(x, y),
        }

        def score(m, x):
            return (
                np.asarray([heuristic(f) for f in x]) if m is None else m.predict_proba(x)[:, 1]
            ).reshape(-1, 1)

        v, vy, _ = get("validation")
        fitted = {}
        for name, m in models.items():
            raw = score(m, v)
            cal = LogisticRegression(C=100).fit(raw, vy)
            fitted[name] = (cal, tune(vy, cal.predict_proba(raw)[:, 1]))
        lr = models["logistic"]
        cal, t = fitted["logistic"]
        (MODEL_DIR / "ranker.json").write_text(
            json.dumps(
                {
                    "features": FEATURES,
                    "weights": lr.coef_[0].tolist(),
                    "bias": lr.intercept_[0],
                    "cal": [cal.coef_[0, 0], cal.intercept_[0]],
                    "thresholds": t,
                }
            )
        )
        z, zy, pairs = get("test")
        for name, m in models.items():
            cal, t = fitted[name]
            start = perf_counter()
            s = cal.predict_proba(score(m, z))[:, 1]
            result[name] = assess(
                zy, pairs, result["test"], s, t, (perf_counter() - start) * 1000
            )
            print(name, result[name], flush=True)
    (out / "results.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
