# -*- coding: utf-8 -*-
"""判据有效性检查：蜕变关系（metamorphic relations）。

回答的问题不是"代码是否照规则跑"，而是"规则给出的名次是否稳定、可信"。
在既有产物上做（不重跑 OCR），全部变换均可在秒级完成。

    python tools/metamorphic_checks.py --scores out/validation200_local4/scores.csv \
        --samples out/validation200_local4/sample_scores.csv --out out/metamorphic

关系：
  M1 平移不变  全体分数同加常数 c      -> 名次与标签不变
  M2 尺度不变  全体分数同乘正数 k      -> 名次与标签不变
  M3 删末位    去掉最后一名            -> 前序名次与标签不变
  M4 加噪      每个分数叠均匀噪声      -> 统计标签翻转率
  M5 复制拼接  每个样本复制一份        -> 语料级 CER 与区间不变
  M6 乱序      模型输入顺序打乱        -> 名次结果一致
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from src.metrics import bootstrap_ci, bootstrap_diff_ci, corpus_cer  # noqa: E402

REF_SEG, REF_LEVEL = "whole", "P0"


def load_scores(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    mat, protos = {}, set()
    for r in rows:
        key = (r["model"], (r["seg_mode"], r["level"]))
        mat[key] = float(r["cer_fixed"])
        protos.add((r["seg_mode"], r["level"]))
    return mat, sorted(protos)


def load_samples(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    out = []
    for r in rows:
        out.append({
            "model": r["model"], "seg_mode": r["seg_mode"], "level": r["level"],
            "cer": float(r["cer"]), "cer_fixed": float(r["cer_fixed"]),
            "sub_rate": float(r["sub_rate"]), "del_rate": float(r["del_rate"]),
            "ins_rate": float(r["ins_rate"]),
            "ref_len": float(r["ref_len"]),
            "fixed_denom": float(r["fixed_denom"]), "sample_id": r["sample_id"],
        })
    return out


def judge(mat, protos, models, ci_map):
    """按与 run.py 相同的规则给出相邻对判定。ci_map[(a,b)] -> 配对分差区间是否含 0。"""
    ref = (REF_SEG, REF_LEVEL)
    order = sorted(models, key=lambda m: mat[(m, ref)])
    pairs = []
    for a, b in zip(order, order[1:]):
        gap = mat[(b, ref)] - mat[(a, ref)]
        span_a = max(mat[(a, p)] for p in protos) - min(mat[(a, p)] for p in protos)
        span_b = max(mat[(b, p)] for p in protos) - min(mat[(b, p)] for p in protos)
        pair_span = max(abs((mat[(b, p)] - mat[(a, p)]) - gap) for p in protos)
        margin = gap / pair_span if pair_span else float("inf")
        margin_worst = gap / (span_a + span_b) if (span_a + span_b) else float("inf")
        flips = sum(1 for p in protos if mat[(b, p)] - mat[(a, p)] < 0)
        tie = ci_map.get((a, b), False)
        if tie:
            label = "TIE"
        elif margin > 1:
            label = "STABLE"
        elif flips > 0:
            label = "FRAGILE"
        else:
            label = "UNDETERMINED"
        pairs.append({"a": a, "b": b, "gap": round(gap, 6),
                      "pair_span": round(pair_span, 6),
                      "margin": round(margin, 6),
                      "margin_worst": round(margin_worst, 6),
                      "flips": flips, "paired_ci_includes_zero": tie, "label": label})
    return pairs


def paired_ties(samples, models):
    """参考组下配对分差区间是否含 0；返回 (tie_map, ci_map)。"""
    ref = [s for s in samples if (s["seg_mode"], s["level"]) == (REF_SEG, REF_LEVEL)]
    by_model = {m: {s["sample_id"]: s for s in ref if s["model"] == m} for m in models}
    order = sorted(models, key=lambda m: corpus_cer(list(by_model[m].values()))["cer_fixed"])
    ties, cis = {}, {}
    for a, b in zip(order, order[1:]):
        ids = sorted(set(by_model[a]) & set(by_model[b]))
        rows_a = [by_model[a][i] for i in ids]
        rows_b = [by_model[b][i] for i in ids]
        lo, hi = bootstrap_diff_ci(rows_a, rows_b, n_boot=2000,
                                   seed=20260921, key="cer_fixed")
        cis[(a, b)] = (lo, hi)
        ties[(a, b)] = (lo is not None and hi is not None and lo <= 0 <= hi)
    return ties, cis


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", default="out/validation200_local4/scores.csv")
    ap.add_argument("--samples", default="out/validation200_local4/sample_scores.csv")
    ap.add_argument("--out", default="out/metamorphic")
    ap.add_argument("--noise-eps", default="0.005,0.01,0.02")
    ap.add_argument("--noise-trials", type=int, default=200)
    args = ap.parse_args()

    mat, protos = load_scores(args.scores)
    samples = load_samples(args.samples)
    models = sorted({m for m, _ in mat})
    ci_map, ci = paired_ties(samples, models)
    base = judge(mat, protos, models, ci_map)

    results = {"relations": [], "baseline": base}

    def cmp(tag, name, got, expect=None):
        same = [p["label"] for p in got] == [p["label"] for p in (expect or base)]
        results["relations"].append({"id": tag, "name": name, "pass": bool(same),
                                     "pairs": got})

    # M1 平移
    for c in (0.5,):
        m2 = {k: v + c for k, v in mat.items()}
        cmp("M1", f"全体分数 +{c}", judge(m2, protos, models, ci_map))
    # M2 尺度
    for k in (0.5, 2.0):
        m2 = {key: v * k for key, v in mat.items()}
        cmp("M2", f"全体分数 ×{k}", judge(m2, protos, models, ci_map))
    # M3 删末位
    last = base[-1]["b"]
    rest = [m for m in models if m != last]
    sub = {k: v for k, v in mat.items() if k[0] in rest}
    cmp("M3", f"删掉末位 {last}", judge(sub, protos, rest, ci_map), base[:-1])
    # M4 加噪
    rng = random.Random(20260921)
    noise = []
    for eps in [float(x) for x in args.noise_eps.split(",")]:
        changed = 0
        detail = {p["a"] + "/" + p["b"]: 0 for p in base}
        for _ in range(args.noise_trials):
            m2 = {k: v + rng.uniform(-eps, eps) for k, v in mat.items()}
            got = judge(m2, protos, models, ci_map)
            for p0, p1 in zip(base, got):
                if p0["label"] != p1["label"]:
                    changed += 1
                    detail[p0["a"] + "/" + p0["b"]] += 1
        noise.append({"eps": eps, "trials": args.noise_trials, "label_changes": changed,
                      "per_pair": detail})
    results["noise"] = noise
    # 加噪是否「应当」改变标签：每个分数最多被扰动 eps，配对跨度最多增加 2eps。
    # 因此 2eps 小于最小余量 gap−pair_span 时，STABLE 不可能被噪声推翻；
    # 超过这个界再变化，是边界行为，不是判据缺陷。
    slacks = [p["gap"] - p["pair_span"] for p in base if p["margin"] > 1]
    safe_eps = (min(slacks) / 2.0) if slacks else 0.0
    ok_noise = all(n["label_changes"] == 0 for n in noise if n["eps"] < safe_eps)
    results["relations"].append({
        "id": "M4", "name": "加噪稳定性（统计）", "pass": bool(ok_noise),
        "safe_eps": safe_eps,
        "note": "eps 小于最小余量一半时不改变标签；超过后出现变化属于边界行为",
        "noise": noise,
    })
    # M5 复制拼接
    dup = []
    for s in samples:
        dup.append(dict(s))
        d = dict(s); d["_dup"] = 1; dup.append(d)
    ref = [s for s in samples if (s["seg_mode"], s["level"]) == (REF_SEG, REF_LEVEL)]
    same_cer = True
    for m in models:
        rows = [s for s in ref if s["model"] == m]
        rows_d = [s for s in dup if s["model"] == m and (s["seg_mode"], s["level"]) == (REF_SEG, REF_LEVEL)]
        a = corpus_cer(rows)["cer_fixed"]; b = corpus_cer(rows_d)["cer_fixed"]
        if abs(a - b) > 1e-12:
            same_cer = False
    results["relations"].append({"id": "M5", "name": "复制拼接（语料 CER 不变）", "pass": bool(same_cer)})
    # M6 乱序
    shuffled = models[:]
    random.Random(7).shuffle(shuffled)
    got = judge(mat, protos, shuffled, ci_map)
    same_order = [(p["a"], p["b"], p["label"]) for p in got] == [(p["a"], p["b"], p["label"]) for p in base]
    results["relations"].append({"id": "M6", "name": "模型输入顺序打乱", "pass": bool(same_order), "pairs": got})

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "metamorphic.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    lines = ["# 判据有效性：蜕变关系检查", "", "基线判定（应与 verdicts.csv 一致）：", ""]
    for p in base:
        lines.append(f"- {p['a']} / {p['b']}：gap {p['gap']:.4f}，配对跨度 {p['pair_span']:.4f}，"
                     f"margin {p['margin']:.4f}（最坏界 {p['margin_worst']:.4f}），"
                     f"逆序 {p['flips']}，配对区间含 0 {p['paired_ci_includes_zero']} → **{p['label']}**")
    lines += ["", "## 关系", ""]
    for r in results["relations"]:
        lines.append(f"- {r['id']} {r['name']}：{'通过' if r['pass'] else '未通过'}")
    lines += ["", "## 加噪", ""]
    lines.append(f"- 安全扰动上限（最小余量的一半）：eps < {safe_eps:.4f} 时标签不应改变")
    for n in noise:
        lines.append(f"- ε={n['eps']}，{n['trials']} 次，标签变化 {n['label_changes']} 次；分对：{n['per_pair']}")
    open(os.path.join(args.out, "metamorphic.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")

    print("\n".join(lines))


if __name__ == "__main__":
    main()
