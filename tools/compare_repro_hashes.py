#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐字节比对两次运行的产物，用于跨机器复现记录。

用法：
    python tools/compare_repro_hashes.py out/validation200_local4 out/repro_ci

全部一致返回 0，任一文件缺失或哈希不同返回 1。
输出只用 ASCII，避免 Windows 控制台编码差异影响记录。
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

REQUIRED = [
    "scores.csv",
    "rank_matrix.csv",
    "stability.csv",
    "verdicts.csv",
    "protocol_curve.csv",
    "pair_protocol_details.csv",
    "sample_scores.csv",
    "meta.json",
    "report.html",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare two RankStab output dirs.")
    parser.add_argument("expected", help="committed reference output directory")
    parser.add_argument("actual", help="freshly generated output directory")
    args = parser.parse_args()

    expected = Path(args.expected)
    actual = Path(args.actual)
    bad = 0

    print("%-24s %-8s %s" % ("file", "status", "sha256"))
    print("-" * 78)
    for name in REQUIRED:
        left = expected / name
        right = actual / name
        if not left.is_file() or not right.is_file():
            missing = []
            if not left.is_file():
                missing.append("expected")
            if not right.is_file():
                missing.append("actual")
            print("%-24s %-8s missing: %s" % (name, "MISSING", ", ".join(missing)))
            bad += 1
            continue
        left_hash = sha256(left)
        right_hash = sha256(right)
        if left_hash == right_hash:
            print("%-24s %-8s %s" % (name, "MATCH", right_hash))
        else:
            print("%-24s %-8s %s -> %s" % (name, "DIFF", left_hash[:12], right_hash[:12]))
            bad += 1

    print("-" * 78)
    print("%d/%d artifacts byte-identical" % (len(REQUIRED) - bad, len(REQUIRED)))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())