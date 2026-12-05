# -*- coding: utf-8 -*-
"""只读核对：00_主口径表.md 的数字与 out/validation200_local4 产出一致。

用法（在 02_code 下）：
    python tools/check_main_numbers.py --out ../04_实验产物/20261204_首批提升/主口径一致性核验.json

不重新跑评测、不改任何产物；只解析主口径表文本并从 CSV 重算，逐项给出通过/失败。
表内数字按标注精度比较（四舍五入后相等即通过）。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE = os.path.join(HERE, "..", "09_国赛", "00_主口径表.md")
OUT_DIR = os.path.join(HERE, "out", "validation200_local4")
WHOLE6_DIR = os.path.join(HERE, "out", "validation200_local4_whole6")


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def table_row(text, keyword):
    for line in text.splitlines():
        if line.startswith("|") and keyword in line:
            return line
    raise AssertionError("主口径表缺少行：%s" % keyword)


def numbers(text):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]


class Checker:
    def __init__(self):
        self.items = []

    def check(self, name, expected, computed, decimals=None):
        if decimals is None:
            ok = expected == computed
        else:
            ok = abs(expected - computed) <= 0.5 * 10 ** (-decimals) + 1e-12
        self.items.append({"check": name, "table": expected, "computed": computed,
                           "pass": bool(ok)})
        return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out", "main_numbers_check.json"))
    args = ap.parse_args()

    text = open(TABLE, encoding="utf-8").read()
    scores = read_csv(os.path.join(OUT_DIR, "scores.csv"))
    verdicts = read_csv(os.path.join(OUT_DIR, "verdicts.csv"))
    details = read_csv(os.path.join(OUT_DIR, "pair_protocol_details.csv"))
    samples = read_csv(os.path.join(OUT_DIR, "sample_scores.csv"))
    meta = json.load(open(os.path.join(OUT_DIR, "meta.json"), encoding="utf-8"))

    by_key = {(r["seg_mode"], r["level"], r["model"]): r for r in scores}
    models = ["ppocr-v6", "cnocr", "easyocr", "windows_ocr"]
    c = Checker()

    # 一、参考组 CER（whole/P0，四舍五入到 4 位）
    row = table_row(text, "参考组 CER")
    expected = numbers(row.split("|")[2])
    actual = [float(by_key[("whole", "P0", m)]["cer_fixed"]) for m in models]
    for m, e, a in zip(models, expected, actual):
        c.check("参考组CER/%s" % m, e, a, 4)

    # 二、单配置跨 18 组跨度
    row = table_row(text, "单配置跨 18 组跨度")
    expected = numbers(row.split("|")[2])
    for m, e in zip(models, expected):
        vals = [float(r["cer_fixed"]) for r in scores if r["model"] == m]
        c.check("跨度/%s" % m, e, max(vals) - min(vals), 4)
        c.check("组数/%s" % m, 18, len(vals), 0)

    # 三、相邻对配对跨度
    row = table_row(text, "相邻对配对跨度")
    expected = numbers(row.split("|")[2])
    for (a, b), e in zip([("ppocr-v6", "cnocr"), ("cnocr", "easyocr"),
                          ("easyocr", "windows_ocr")], expected):
        v = next(r for r in verdicts if r["model_a"] == a and r["model_b"] == b)
        c.check("配对跨度/%s-%s" % (a, b), e, float(v["pair_span"]), 4)

    # 四、三对判定明细
    for idx, keyword in enumerate(("相邻对 1：", "相邻对 2：", "相邻对 3："), 1):
        line = table_row(text, keyword)
        m = re.search(
            r"gap ([\d.]+)，配对跨度 ([\d.]+)，margin ([\d.]+)（最坏界 ([\d.]+)），"
            r"逆序 (\d+)，\*\*(\w+)\*\*", line)
        assert m, "判定行格式变化：%s" % keyword
        e_gap, e_span, e_margin, e_worst, e_flip, e_verdict = m.groups()
        v = next(r for r in verdicts if int(r["rank"]) == idx)
        c.check("gap/%d" % idx, float(e_gap), float(v["gap"]), 4)
        c.check("pair_span/%d" % idx, float(e_span), float(v["pair_span"]), 4)
        c.check("margin/%d" % idx, float(e_margin), float(v["margin"]), 3)
        c.check("margin_worst/%d" % idx, float(e_worst), float(v["margin_worst"]), 4)
        c.check("flipped/%d" % idx, int(e_flip), int(v["flipped_groups"]), 0)
        c.check("verdict/%d" % idx, e_verdict, v["verdict"])

    # 五、汇总与逆序明细
    line = table_row(text, "三对汇总")
    m = re.search(r"STABLE (\d+) / FRAGILE (\d+) / TIE (\d+) / UNDETERMINED (\d+)；"
                  r"逆序 (\d+) 对、(\d+) 条记录", line)
    assert m, "汇总行格式变化"
    counts = {k: sum(1 for r in verdicts if r["verdict"] == k)
              for k in ("STABLE", "FRAGILE", "TIE", "UNDETERMINED")}
    for k, e in zip(("STABLE", "FRAGILE", "TIE", "UNDETERMINED"), m.groups()[:4]):
        c.check("汇总/%s" % k, int(e), counts[k], 0)
    flipped_pairs = sum(1 for r in verdicts if int(r["flipped_groups"]) > 0)
    flipped_records = sum(int(r["flipped_groups"]) for r in verdicts)
    c.check("汇总/逆序对", int(m.group(5)), flipped_pairs, 0)
    c.check("汇总/逆序记录", int(m.group(6)), flipped_records, 0)

    line = table_row(text, "逆序明细")
    diffs = {}
    for mode in ("whole", "para_merge"):
        r = next(x for x in details if x["seg_mode"] == mode and x["level"] == "P5"
                 and x["model_a"] == "easyocr" and x["model_b"] == "windows_ocr")
        diffs[mode] = float(r["difference_b_minus_a"])
        m = re.search(mode + r"/P5\s*[−-]\s*([\d.]+)", line)
        assert m, "逆序明细缺 %s：%s" % (mode, line)
        c.check("逆序明细/%s" % mode, -float(m.group(1)), diffs[mode], 4)

    # 六、换位两侧 cer_fixed（whole/P4->P5）
    line = table_row(text, "换位两侧分数")
    m = re.search(r"EasyOCR P4 ([\d.]+) → P5 ([\d.]+)；Windows OCR P4 ([\d.]+) → P5 ([\d.]+)", line)
    assert m, "换位行格式变化"
    pairs = [("easyocr", 4, m.group(1)), ("easyocr", 5, m.group(2)),
             ("windows_ocr", 4, m.group(3)), ("windows_ocr", 5, m.group(4))]
    for model, level, e in pairs:
        c.check("换位分数/%s/P%d" % (model, level), float(e),
                float(by_key[("whole", "P%d" % level, model)]["cer_fixed"]), 4)

    # 七、Windows OCR 插入率均值（whole/P0）
    line = table_row(text, "Windows OCR 插入率")
    expected = float(re.match(r"([\d.]+)", line.split("|")[2].strip()).group(1))
    vals = [float(r["ins_rate"]) for r in samples
            if r["seg_mode"] == "whole" and r["level"] == "P0" and r["model"] == "windows_ocr"]
    c.check("插入率/Windows/P0", expected, sum(vals) / len(vals), 3)
    c.check("插入率样本数", 200, len(vals), 0)

    # 八、整页六组 margin
    line = table_row(text, "整页六组对照 margin")
    expected = numbers(line.split("|")[2])[:3]
    whole6 = read_csv(os.path.join(WHOLE6_DIR, "verdicts.csv"))
    for i, e in enumerate(expected):
        c.check("整页六组/margin%d" % (i + 1), e, float(whole6[i]["margin"]), 4)
        c.check("整页六组/verdict%d" % (i + 1), ["STABLE", "STABLE", "FRAGILE"][i],
                whole6[i]["verdict"])

    # 九、meta 与表头一致
    header = next(ln for ln in text.splitlines() if "bootstrap 2000 次" in ln)
    c.check("meta/n_samples", 200, meta.get("n_samples"), 0)
    c.check("meta/n_models", 4, meta.get("n_models"), 0)
    c.check("meta/n_groups", 18, meta.get("n_groups"), 0)
    c.check("meta/bootstrap_n", int(re.search(r"bootstrap (\d+) 次", header).group(1)),
            meta.get("bootstrap_n"), 0)
    c.check("meta/bootstrap_seed", 20260921, meta.get("bootstrap_seed"), 0)
    c.check("meta/n_units", int(re.search(r"按 (\d+) 个", header).group(1)),
            meta.get("bootstrap_n_units"), 0)
    c.check("meta/ref", "whole/P0", verdicts[0]["ref_group"])

    failed = [x for x in c.items if not x["pass"]]
    report = {"source": os.path.relpath(TABLE, HERE), "checks": len(c.items),
              "failed": len(failed), "items": c.items}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    for x in failed:
        print("FAIL %-28s 表=%r 实算=%r" % (x["check"], x["table"], x["computed"]))
    print("核对 %d 项，失败 %d 项；报告：%s" % (len(c.items), len(failed), args.out))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())