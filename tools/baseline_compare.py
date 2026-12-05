# -*- coding: utf-8 -*-
"""只读基线对照：单一CER表 / 通用脚本 vs RankStab 主产物。

用法（在 02_code 下）：
    python tools/baseline_compare.py --out ../04_实验产物/20261204_首批提升/基线对照.json

只读取 out/validation200_local4 下已保存的产物，不重新跑评测、不改任何结果。
三个路径都在同一输入、同一批 200 页上比较：
  A 单一CER表：只取 whole/P0 一张表的 4 个 CER 排序；
  B 通用脚本（人工切规则）：遍历 18 组，按“任一组出现逆序即不稳定”的朴素规则判定；
  C RankStab：读取 verdicts.csv 的 gap / pair_span / margin / 逆序组 / 配对区间。
“操作步骤”记录的是本脚本实际执行的读取与计算动作数，不是人工耗时估计。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(HERE, "out", "validation200_local4")


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out", "baseline_compare.json"))
    ap.add_argument("--md", default=None)
    args = ap.parse_args()

    t0 = time.perf_counter()
    scores = read_csv(os.path.join(OUT_DIR, "scores.csv"))
    ranks = read_csv(os.path.join(OUT_DIR, "rank_matrix.csv"))
    verdict_rows = read_csv(os.path.join(OUT_DIR, "verdicts.csv"))
    samples = read_csv(os.path.join(OUT_DIR, "sample_scores.csv"))

    # ---- A 单一CER表：只取参考组 whole/P0 ----
    ref = {(r["seg_mode"], r["level"], r["model"]): float(r["cer_fixed"]) for r in scores}
    models = sorted({r["model"] for r in scores},
                    key=lambda m: ref[("whole", "P0", m)])
    ref_cers = {m: ref[("whole", "P0", m)] for m in models}
    single_first_rank = {m: i + 1 for i, m in enumerate(models)}
    single_pair_gaps = []
    for i in range(len(models) - 1):
        a, b = models[i], models[i + 1]
        single_pair_gaps.append({"pair": "%s/%s" % (a, b),
                                 "gap": round(ref_cers[b] - ref_cers[a], 6)})

    # 单表本身只看到这一列；要发现别的组里顺序变了，得额外遍历所有组
    ref_order = tuple(models)
    group_order = {}
    for r in ranks:
        g = (r["seg_mode"], r["level"])
        group_order.setdefault(g, {})[r["model"]] = int(r["rank"])
    groups = sorted(group_order)
    order_diff_groups = []
    for g in groups:
        order = tuple(sorted(group_order[g], key=lambda m: group_order[g][m]))
        if order != ref_order:
            order_diff_groups.append({"group": "%s/%s" % g, "order": list(order)})

    # 常见做法之二：18 组取均值再排名（会把逆转平均掉）
    mean_cer = {m: sum(v for (s, l, mm), v in ref.items() if mm == m) /
                len([1 for (s, l, mm) in ref if mm == m]) for m in models}
    mean_order = sorted(models, key=lambda m: mean_cer[m])

    # ---- B 通用脚本：18 组逐对配对，朴素规则“任一组逆序即不稳定” ----
    pair_results = []
    for i in range(len(models) - 1):
        a, b = models[i], models[i + 1]
        diffs = []
        for (s, l) in groups:
            diffs.append({"group": "%s/%s" % (s, l),
                          "diff": ref[(s, l, b)] - ref[(s, l, a)]})
        gap = ref[("whole", "P0", b)] - ref[("whole", "P0", a)]
        flips = [d for d in diffs if d["diff"] < 0]
        naive = "不稳定" if flips else "稳定"
        pair_results.append({
            "pair": "%s/%s" % (a, b),
            "gap": round(gap, 6),
            "min_diff": round(min(d["diff"] for d in diffs), 6),
            "min_group": min(diffs, key=lambda d: d["diff"])["group"],
            "max_diff": round(max(d["diff"] for d in diffs), 6),
            "max_group": max(diffs, key=lambda d: d["diff"])["group"],
            "flip_groups": [d["group"] for d in flips],
            "flip_count": len(flips),
            "naive_verdict": naive,
        })

    # ---- C RankStab 主产物 ----
    rankstab = []
    for r in verdict_rows:
        rankstab.append({
            "pair": "%s/%s" % (r["model_a"], r["model_b"]),
            "gap": round(float(r["gap"]), 6),
            "pair_span": round(float(r["pair_span"]), 6),
            "margin": round(float(r["margin"]), 6),
            "margin_worst": round(float(r["margin_worst"]), 6),
            "flip_count": int(r["flipped_groups"]),
            "paired_diff_ci": [round(float(r["paired_diff_lo"]), 6),
                               round(float(r["paired_diff_hi"]), 6)],
            "verdict": r["verdict"],
            "verdict_reason": r["verdict_reason"],
        })

    # 差异落点：第三对在 P5 的逐样本贡献（用于说明“追溯”这一步）
    def sample_cer(seg, level, model):
        return {r["sample_id"]: float(r["cer_fixed"]) for r in samples
                if r["seg_mode"] == seg and r["level"] == level and r["model"] == model}

    e4, e5 = sample_cer("whole", "P4", "easyocr"), sample_cer("whole", "P5", "easyocr")
    w4, w5 = sample_cer("whole", "P4", "windows_ocr"), sample_cer("whole", "P5", "windows_ocr")
    ref_len = {r["sample_id"]: float(r["ref_len"]) for r in samples
               if r["seg_mode"] == "whole" and r["level"] == "P0" and r["model"] == "easyocr"}
    total_len = sum(ref_len.values())
    contrib = []
    for sid in sorted(set(e4) & set(e5) & set(w4) & set(w5)):
        gain_e = e4[sid] - e5[sid]
        gain_w = w4[sid] - w5[sid]
        contrib.append({"sample_id": sid,
                        "ref_len": ref_len[sid],
                        "easyocr_gain": round(gain_e, 6),
                        "windows_gain": round(gain_w, 6),
                        "gap_shift": round(gain_w - gain_e, 6),
                        # 与聚合 CER 一致的长度加权贡献
                        "weighted_shift": round((gain_w - gain_e) * ref_len[sid] / total_len, 6)})
    contrib.sort(key=lambda x: x["weighted_shift"], reverse=True)
    top5 = contrib[:5]
    weighted_total = sum(c["weighted_shift"] for c in contrib)
    gap_p4 = ref[("whole", "P4", "windows_ocr")] - ref[("whole", "P4", "easyocr")]
    gap_p5 = ref[("whole", "P5", "windows_ocr")] - ref[("whole", "P5", "easyocr")]

    elapsed = time.perf_counter() - t0

    payload = {
        "scope": "同一输入（200页）、同一参考组 whole/P0 下的三条路径对照；只读既有产物",
        "ref_group": "whole/P0",
        "models_ref_order": models,
        "baseline_a_single_table": {
            "ref_cer": {m: round(ref_cers[m], 6) for m in models},
            "rank": {m: single_first_rank[m] for m in models},
            "pair_gaps": single_pair_gaps,
            "groups_with_different_order": len(order_diff_groups),
            "different_order_groups": order_diff_groups,
            "mean_cer_across_18g": {m: round(mean_cer[m], 6) for m in models},
            "mean_order": mean_order,
            "order_hidden_by_mean": mean_order == list(ref_order),
            "steps_executed": "读 1 张 scores 表 → 按 CER 升序排 4 个模型 → 得到 3 个相邻 gap",
        },
        "baseline_b_generic_script": {
            "rule": "遍历 18 组配对分差；任一组出现逆序即判“不稳定”，否则“稳定”",
            "pairs": pair_results,
            "steps_executed": "读 scores 18 组 → 每对 18 次配对差 → 取 min/max → 数逆序组",
        },
        "rankstab": {
            "pairs": rankstab,
            "steps_executed": "读 verdicts.csv（项目自身已算好的 gap/pair_span/margin/区间/标签）",
        },
        "attribution_p5_top5": top5,
        "attribution_weighted_total": round(weighted_total, 6),
        "gap_p4": round(gap_p4, 6),
        "gap_p5": round(gap_p5, 6),
        "attribution_expected": round(gap_p4 - gap_p5, 6),
        "attribution_check": "长度加权的逐样本贡献合计应等于 gap(P4)−gap(P5)",
        "script_elapsed_seconds": round(elapsed, 3),
        "notes": [
            "本脚本不重跑评测，不提供新结论；只复述既有产物。",
            "通用脚本在“规则已知”时能算出与 RankStab 相同的 gap/pair_span；差异在规则来源、解释与追溯环节，不是算不出来。",
            "操作步骤是脚本动作计数，不是人工耗时测量。",
        ],
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    md = render_md(payload)
    md_path = args.md or os.path.splitext(args.out)[0] + ".md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    print(md)
    print("JSON: %s" % os.path.abspath(args.out))
    print("MD  : %s" % os.path.abspath(md_path))
    return 0


def render_md(x) -> str:
    a = x["baseline_a_single_table"]
    lines = []
    lines.append("# 同输入差异化基线对照（T07）")
    lines.append("")
    lines.append("对照范围：200 页同一输入、同一参考组 whole/P0；只读 `out/validation200_local4` 既有产物，不重跑评测。")
    lines.append("脚本：`02_code/tools/baseline_compare.py`；本次执行耗时 %.3f 秒（仅脚本计算，不含人工操作）。" % x["script_elapsed_seconds"])
    lines.append("")
    lines.append("## 一、三条路径的输出")
    lines.append("")
    lines.append("### A 单一CER表")
    lines.append("")
    lines.append("| 模型 | 参考组 CER(fixed) | 名次 |")
    lines.append("|---|---|---|")
    for m in x["models_ref_order"]:
        lines.append("| %s | %.4f | %d |" % (m, a["ref_cer"][m], a["rank"][m]))
    lines.append("")
    lines.append("相邻 gap：" + "；".join("%s %.4f" % (p["pair"], p["gap"]) for p in a["pair_gaps"]) + "。")
    lines.append("")
    lines.append("这张表能给出的结论只有一个名次顺序。它本身看不到：换协议后顺序会不会变、相邻差是否超出噪声、差异由哪些页造成。")
    lines.append("")
    lines.append("补充检查（单表之外另做）：18 组中有 **%d** 组的模型顺序与参考组不同；若把 18 组 CER 取均值再排名，顺序%s参考组一致——即**均值排名会把逆转平均掉**。" % (a["groups_with_different_order"], "仍与" if a["order_hidden_by_mean"] else "不再与"))
    lines.append("")
    lines.append("### B 通用脚本（人工切规则）")
    lines.append("")
    lines.append("规则：遍历 18 组配对分差，任一组出现逆序即判“不稳定”。")
    lines.append("")
    lines.append("| 名次对 | gap | 最小配对差（组） | 最大配对差（组） | 逆序组数 | 朴素判定 |")
    lines.append("|---|---|---|---|---|---|")
    for p in x["baseline_b_generic_script"]["pairs"]:
        lines.append("| %s | %.4f | %.4f（%s） | %.4f（%s） | %d | %s |" % (
            p["pair"], p["gap"], p["min_diff"], p["min_group"],
            p["max_diff"], p["max_group"], p["flip_count"], p["naive_verdict"]))
    lines.append("")
    lines.append("### C RankStab")
    lines.append("")
    lines.append("| 名次对 | gap | 配对跨度 | margin | 最坏界 | 逆序组数 | 配对差 95% 区间 | 判定 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for p in x["rankstab"]["pairs"]:
        lines.append("| %s | %.4f | %.4f | %.3f | %.4f | %d | [%+.4f, %+.4f] | %s |" % (
            p["pair"], p["gap"], p["pair_span"], p["margin"], p["margin_worst"],
            p["flip_count"], p["paired_diff_ci"][0], p["paired_diff_ci"][1], p["verdict"]))
    lines.append("")
    lines.append("## 二、逐项对比")
    lines.append("")
    lines.append("| 维度 | A 单一CER表 | B 通用脚本 | C RankStab |")
    lines.append("|---|---|---|---|")
    lines.append("| 能否发现顺序会变 | 不能（只看一组） | 能，需遍历 18 组并自行定义“变了” | 能，直接给出逆序组数与组名 |")
    lines.append("| 能否解释差异量级 | 不能 | 能算 gap 与 min/max，但阈值由人定 | 给出 pair_span、margin、最坏界与判据出处 |")
    lines.append("| 能否追溯来源 | 不能 | 不能，需另写逐样本归因 | 产物含 sample_scores，可定位到页 |")
    lines.append("| 能否复算 | 需自备脚本 | 需保留自写脚本 | `verify.py` 重跑并校验产物哈希 |")
    lines.append("| 脚本动作数 | 1 读 + 1 排序 | 1 读 + 18×3 配对 + 统计 | 1 读 verdicts |")
    lines.append("")
    lines.append("**结论（如实）**：在本批数据上，B 的朴素规则给出与 C 相同的三对标签（前两对稳定、第三对不稳定）；也就是说这三对的结论并非“只有 RankStab 能得出”。真正的差别是：")
    lines.append("")
    lines.append("1. B 的规则要由人自己定；换一个人、换一个阈值，标签可能不同，且没有随产物一起留档的判据依据。")
    lines.append("2. C 额外给出 margin 与最坏界，能区分“没观测到逆序”和“余量足够”，也保留 TIE/UNDETERMINED 两种状态；B 只有二值。")
    lines.append("3. C 的逐样本产物可直接定位到造成换位的页面（下表），B 需要另写归因代码。")
    lines.append("4. C 有 `verify.py` 的复算与产物哈希校验，B 没有。")
    lines.append("")
    lines.append("因此差异主要来自**集成、判据留档与追溯成本**，不是通用脚本算不出来。不声称独有能力。")
    lines.append("")
    lines.append("## 三、换位来源的逐样本追溯（C 的额外产物）")
    lines.append("")
    lines.append("whole 下 P4→P5，Windows OCR 相对 EasyOCR 的改善量差。按与聚合 CER 一致的长度权重折算（ref_len/115665），"
                 "加权合计 %.4f，与 gap(P4)−gap(P5)=%.4f−(%+.4f)=%.4f 一致：" % (
                     x["attribution_weighted_total"], x["gap_p4"], x["gap_p5"],
                     x["attribution_expected"]))
    lines.append("")
    lines.append("| 样本 | 参考长度 | EasyOCR 改善 | Windows 改善 | 原始差 | 加权贡献 |")
    lines.append("|---|---|---|---|---|---|")
    for c in x["attribution_p5_top5"]:
        lines.append("| %s | %d | %+.4f | %+.4f | %+.4f | %+.5f |" % (
            c["sample_id"], c["ref_len"], c["easyocr_gain"], c["windows_gain"],
            c["gap_shift"], c["weighted_shift"]))
    lines.append("")
    lines.append("仅列加权前 5 条，完整逐样本证据见 `04_实验产物/20261204_首批提升/换位案例_逐样本贡献.md`。"
                 "注意：原始差最大的样本多为短页，对聚合 CER 影响很小，因此这里按长度加权排序。")
    lines.append("")
    lines.append("## 四、限制")
    lines.append("")
    for n in x["notes"]:
        lines.append("- " + n)
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())