#!/usr/bin/env python
"""T03：配对簇 bootstrap 的独立实现复算。

目的：现有 tests 只核对既有产物与台账，不构成独立重算。本脚本**不导入
src.metrics**，直接从逐样本分数表重算「文档级聚合 + 配对重采样 + 分位点」，
再与 out/validation200_local4/verdicts.csv 的 paired_diff_lo/hi 比对。

两种模式：
  1) same-rng：用与主实现相同的随机数序列（random.Random(seed) + randrange），
     端点应**逐位相等**——验证聚合与索引逻辑，而不是运气。
  2) alt-rng：改用 numpy PCG64 的另一次抽样，端点应落在很小的偏差内——
     验证结论不是种子产物。

用法：
  python tools/bootstrap_crosscheck.py \
      --scores out/validation200_local4/sample_scores.csv \
      --gt data/validation200/gt/index.json \
      --verdicts out/validation200_local4/verdicts.csv \
      --out ../04_实验产物/20261205_提升执行/bootstrap独立复算.json
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

N_BOOT = 2000
ALPHA = 0.05
SEED = 20260921
KEY = "cer_fixed"
# verdicts.csv 的端点只保留 6 位小数，独立复算与它的差应落在半个末位内
ROUND_TOL = 5e-7


def read_index(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def load_reference_rows(scores_csv: Path, model: str, seg: str = "whole", level: str = "P0") -> dict:
    """返回 {sample_id: (cer_fixed, 分母)}，只取参考组。"""
    out = {}
    with open(scores_csv, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["seg_mode"] != seg or r["level"] != level or r["model"] != model:
                continue
            denom = int(r.get("fixed_denom") or r["ref_len"] or 0)
            out[r["sample_id"]] = (float(r[KEY]), max(1, denom))
    return out


def aggregate_by_cluster(index: list[dict], per_sample: dict) -> list[tuple[float, int]]:
    """按文档/页面单元聚合，返回 [(簇 CER, 簇分母)]，顺序按簇首次出现。

    簇内 CER 用分母加权（等价于把该簇所有页的编辑距离与分母分别求和再相除）。
    """
    order: list[str] = []
    err: dict[str, float] = {}
    den: dict[str, int] = {}
    for e in index:
        sid = e["sample_id"]
        if sid not in per_sample:
            continue
        cluster = e.get("bootstrap_cluster") or sid
        if cluster not in err:
            order.append(cluster)
            err[cluster] = 0.0
            den[cluster] = 0
        cer, d = per_sample[sid]
        err[cluster] += cer * d
        den[cluster] += d
    return [(err[c] / den[c], den[c]) for c in order]


def corpus(rows: list[tuple[float, int]], idx: list[int]) -> float:
    e = d = 0.0
    for i in idx:
        cer, den = rows[i]
        e += cer * den
        d += den
    return e / d


def quantify(ests: list[float]) -> tuple[float, float]:
    ests = sorted(ests)
    lo = ests[int((ALPHA / 2) * N_BOOT)]
    hi = ests[min(N_BOOT - 1, int((1 - ALPHA / 2) * N_BOOT))]
    return lo, hi


def boot_same_rng(a: list[tuple[float, int]], b: list[tuple[float, int]]) -> tuple[float, float]:
    rng = random.Random(SEED)
    k = len(a)
    ests = []
    for _ in range(N_BOOT):
        draw = [rng.randrange(k) for _ in range(k)]
        ests.append(corpus(b, draw) - corpus(a, draw))
    return quantify(ests)


def boot_alt_rng(a: list[tuple[float, int]], b: list[tuple[float, int]]) -> tuple[float, float]:
    import numpy as np

    rng = np.random.default_rng(SEED + 1)
    k = len(a)
    ests = []
    for _ in range(N_BOOT):
        draw = rng.integers(0, k, size=k).tolist()
        ests.append(corpus(b, draw) - corpus(a, draw))
    return quantify(ests)


def read_verdicts(path: Path) -> dict:
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return {(r["model_a"], r["model_b"]): r for r in csv.DictReader(f)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scores", default="out/validation200_local4/sample_scores.csv")
    ap.add_argument("--gt", default="data/validation200/gt/index.json")
    ap.add_argument("--verdicts", default="out/validation200_local4/verdicts.csv")
    ap.add_argument("--out", default="../04_实验产物/20261205_提升执行/bootstrap独立复算.json")
    args = ap.parse_args()

    index = read_index(Path(args.gt))
    verdicts = read_verdicts(Path(args.verdicts))
    cache = {}
    report = {"meta": {"n_boot": N_BOOT, "alpha": ALPHA, "seed": SEED,
                       "key": KEY, "n_clusters": len({e.get("bootstrap_cluster") or e["sample_id"] for e in index})},
              "pairs": []}
    all_exact = True

    for (a, b), row in verdicts.items():
        for m in (a, b):
            if m not in cache:
                cache[m] = load_reference_rows(Path(args.scores), m)
        ra = aggregate_by_cluster(index, cache[a])
        rb = aggregate_by_cluster(index, cache[b])

        lo1, hi1 = boot_same_rng(ra, rb)
        lo2, hi2 = boot_alt_rng(ra, rb)
        pub_lo, pub_hi = float(row["paired_diff_lo"]), float(row["paired_diff_hi"])
        diff_same = max(abs(lo1 - pub_lo), abs(hi1 - pub_hi))
        exact = diff_same <= ROUND_TOL
        all_exact = all_exact and exact
        report["pairs"].append({
            "pair": [a, b],
            "published": [pub_lo, pub_hi],
            "independent_same_rng": [lo1, hi1],
            "independent_alt_rng": [lo2, hi2],
            "max_abs_diff_same_rng": diff_same,
            "max_abs_diff_alt_rng": max(abs(lo2 - pub_lo), abs(hi2 - pub_hi)),
            "includes_zero_published": pub_lo <= 0 <= pub_hi,
            "includes_zero_same_rng": lo1 <= 0 <= hi1,
            "exact_match": exact,
        })

    report["summary"] = {
        "tolerance": ROUND_TOL,
        "all_pairs_exact_same_rng": all_exact,
        "max_abs_diff_alt_rng": max(p["max_abs_diff_alt_rng"] for p in report["pairs"]),
        "conclusion": ("独立实现与主产物在 6 位小数额度内一致" if all_exact
                       else "存在超出舍入量级的差异，需排查聚合或分位点实现"),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for p in report["pairs"]:
        print("%-22s 发布 [%.6f, %.6f]  独立 [%.6f, %.6f]  偏差 %.2e  精确=%s"
              % ("%s/%s" % tuple(p["pair"]), p["published"][0], p["published"][1],
                 p["independent_same_rng"][0], p["independent_same_rng"][1],
                 p["max_abs_diff_same_rng"], p["exact_match"]))
    print("换随机数源最大端点偏差 %.2e" % report["summary"]["max_abs_diff_alt_rng"])
    print(report["summary"]["conclusion"])
    print("报告:", out.resolve())
    return 0 if all_exact else 1


if __name__ == "__main__":
    raise SystemExit(main())
