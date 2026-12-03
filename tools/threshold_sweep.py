# -*- coding: utf-8 -*-
"""阈值敏感性：把 margin 阈值从 0 扫到 2，看标签怎么变。

    python tools/threshold_sweep.py --verdicts out/validation200_local4/verdicts.csv \
        --out out/metamorphic/threshold_sweep_local4.csv

说明：
  - 阈值 1.0 是命题边界，不是可调参数。本脚本回答的是「若把门槛调大调小，
    哪些对会改变标签」，而不是「挑一个好看的阈值」。
  - TIE 由配对分差区间独立决定，不随阈值变化，因此不在此表中重算。
  - 正确的单调性：调大阈值只会把 STABLE 推向 UNDETERMINED，不会反向。
"""
from __future__ import annotations

import argparse
import csv
import json
import os


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verdicts", default="out/validation200_local4/verdicts.csv")
    ap.add_argument("--out", default="out/metamorphic/threshold_sweep_local4.csv")
    ap.add_argument("--step", type=float, default=0.1)
    ap.add_argument("--hi", type=float, default=2.0)
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.verdicts, encoding="utf-8-sig")))
    pairs = []
    for r in rows:
        pairs.append({
            "pair": "%s / %s" % (r["model_a"], r["model_b"]),
            "margin": None if r["margin"] == "inf" else float(r["margin"]),
            "flips": int(r["flipped_groups"]),
            "label_at_1": r["verdict"],
        })

    n = int(round(args.hi / args.step))
    thresholds = [round(i * args.step, 10) for i in range(n + 1)]
    out = []
    for t in thresholds:
        for p in pairs:
            if p["margin"] is None or p["margin"] > t:
                label = "STABLE"
            elif p["flips"] > 0:
                label = "FRAGILE"
            else:
                label = "UNDETERMINED"
            out.append({"threshold": t, "pair": p["pair"],
                        "margin": ("" if p["margin"] is None else round(p["margin"], 6)),
                        "flipped_groups": p["flips"], "label": label})

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["threshold", "pair", "margin",
                                           "flipped_groups", "label"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(out)

    first_change = {}
    for p in pairs:
        seq = [r["label"] for r in out if r["pair"] == p["pair"]]
        if len(set(seq)) > 1:
            change_at = thresholds[seq.index(seq[-1])]
            first_change[p["pair"]] = change_at
    print(json.dumps({"thresholds": [thresholds[0], thresholds[-1]],
                      "n_rows": len(out),
                      "pairs": {p["pair"]: p["label_at_1"] for p in pairs},
                      "label_change_starts_at": first_change},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
