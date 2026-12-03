# -*- coding: utf-8 -*-
"""参考协议敏感性：换一个参考组，判定会变多少。

    python tools/reference_sensitivity.py --scores out/validation200_local4/scores.csv \
        --ref-seg whole --out out/reference_sensitivity

问题：整套判据以参考组（默认 whole/P0）的 gap 为起点。若换成 P2 或 P4，
名次事实几乎不动，但 gap、配对跨度与标签都可能改变。本脚本把这件事量化，
而不是留到答辩现场被问。

口径说明：
  - 标签按 margin 与翻转组数给出，**不含 TIE 判据**（TIE 依赖 bootstrap 区间，
    只在主参考组上算过）。因此列名是 label_no_ci。
  - 参与组固定为 scores.csv 里的全部组；参考组只在同一 seg 内切换档位。
  - 全部输入来自既有产物，不重跑 OCR。
"""
from __future__ import annotations

import argparse
import csv
import json
import os

LEVELS = ["P0", "P1", "P2", "P3", "P4", "P5"]


def load(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    mat, models, groups = {}, set(), set()
    for r in rows:
        key = (r["model"], r["seg_mode"], r["level"])
        mat[key] = float(r["cer_fixed"])
        models.add(r["model"])
        groups.add((r["seg_mode"], r["level"]))
    return mat, sorted(models), sorted(groups)


def judge(mat, models, groups, ref):
    order = sorted(models, key=lambda m: (mat[(m,) + ref], m))
    out = []
    for a, b in zip(order, order[1:]):
        gap = mat[(b,) + ref] - mat[(a,) + ref]
        pair_span = max(abs((mat[(b,) + g] - mat[(a,) + g]) - gap) for g in groups)
        flips = sum(1 for g in groups if mat[(b,) + g] - mat[(a,) + g] < 0)
        margin = gap / pair_span if pair_span else float("inf")
        if margin > 1:
            label = "STABLE"
        elif flips > 0:
            label = "FRAGILE"
        else:
            label = "UNDETERMINED"
        out.append({"pair": a + " / " + b, "ref": ref[1], "gap": round(gap, 6),
                    "pair_span": round(pair_span, 6),
                    "margin": round(margin, 6), "flips": flips, "label_no_ci": label})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", default="out/validation200_local4/scores.csv")
    ap.add_argument("--ref-seg", default="whole")
    ap.add_argument("--out", default="out/reference_sensitivity")
    args = ap.parse_args()

    mat, models, groups = load(args.scores)
    refs = [(args.ref_seg, lvl) for lvl in LEVELS if (args.ref_seg, lvl) in groups]
    table = []
    for ref in refs:
        table.extend(judge(mat, models, groups, ref))

    os.makedirs(args.out, exist_ok=True)
    csv_path = os.path.join(args.out, "reference_sensitivity.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(table)

    def norm(pair):
        return " / ".join(sorted(pair.split(" / ")))

    # 参考档位会改变相邻关系（P5 下 EasyOCR 与 Windows 互换），
    # 因此按无序模型对归并，缺失的组合记为「非相邻」。
    canon = []
    for row in table:
        key = norm(row["pair"])
        if key not in canon:
            canon.append(key)
    cell = {}
    for row in table:
        cell[(norm(row["pair"]), row["ref"])] = row["label_no_ci"]

    changed = {}
    ref_names = [r[1] for r in refs]
    for p in canon:
        labels = [cell.get((p, r), "非相邻") for r in ref_names]
        if len(set(labels)) > 1:
            changed[p] = labels

    summary = {
        "ref_seg": args.ref_seg,
        "refs": ref_names,
        "n_pairs": len(canon),
        "pairs_with_label_change": sorted(changed),
        "per_pair": {p: {r: cell.get((p, r), "非相邻") for r in ref_names}
                     for p in canon},
    }
    with open(os.path.join(args.out, "reference_sensitivity.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)

    lines = ["# 参考协议敏感性（不含 TIE 判据）", "",
             f"参考切分：{args.ref_seg}；参考档位：{' → '.join(summary['refs'])}", "",
             "同一对模型在不同参考档位下是否为相邻对、以及对应标签：", ""]
    lines.append("| 名次对 | " + " | ".join(summary["refs"]) + " |")
    lines.append("|---|" + "---|" * len(summary["refs"]))
    for p in canon:
        labels = [cell.get((p, r), "非相邻") for r in summary["refs"]]
        lines.append("| " + p + " | " + " | ".join(labels) + " |")
    lines += ["", f"标签随参考档位变化的相邻对：{len(changed)} / {len(canon)}", ""]
    for p in sorted(changed):
        lines.append(f"- {p}：" + "，".join(
            f"{r}={cell.get((p, r), '非相邻')}" for r in summary["refs"]))
    md = "\n".join(lines) + "\n"
    open(os.path.join(args.out, "reference_sensitivity.md"), "w", encoding="utf-8").write(md)
    print(md)


if __name__ == "__main__":
    main()
