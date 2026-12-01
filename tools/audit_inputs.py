# -*- coding: utf-8 -*-
"""输入审计：在评分之前识别不可比的模型输出。

这不是排行榜，也不评价模型能力。它只回答一个前置问题：
同一批真值上，某个输出是否具备被当作「该模型解析结果」来比较的最低条件。

用法（从 02_code 目录执行）：

    python tools/audit_inputs.py \
      --gt data/validation200/gt \
      --models data/validation200/models_out \
      --out out/input_audit

产物：
    input_audit.csv          逐模型、逐样本的规模与可疑标记
    input_audit_summary.json 逐模型汇总
    input_audit.md           可直接放进材料的中文摘要

判定只使用真值索引、输出文本和字符构成，不调用评分器，也不修改任何输入。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.flatten import md_to_plain  # noqa: E402

CJK_RE = re.compile(r"[\u3400-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")
CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
NARRATION_RE = re.compile(
    r"summary of visible text|the image appears|this summary captures|"
    r"the (?:chart|diagram|figure|image) (?:shows|contains|appears)",
    re.I,
)


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def char_counts(text: str) -> dict:
    return {
        "chars": len(text),
        "cjk": len(CJK_RE.findall(text)),
        "latin": len(LATIN_RE.findall(text)),
        "cyrillic": len(CYRILLIC_RE.findall(text)),
        "nonspace": len(re.sub(r"\s", "", text)),
    }


def load_index(gt_dir: str) -> list[dict]:
    path = os.path.join(gt_dir, "index.json")
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError("index.json 必须是样本对象数组")
    for row in data:
        if "sample_id" not in row:
            raise ValueError("index.json 缺少 sample_id")
    return data


def is_cjk_page(meta: dict, gt: dict) -> bool:
    """按索引语言优先判定；没有语言字段时用真值汉字占比兜底。"""
    lang = str(meta.get("language", "")).lower()
    if lang in {"simplified_chinese", "traditional_chinese", "en_ch_mixed", "mixed"}:
        return True
    if lang == "english":
        return False
    return gt["cjk"] >= 20 or (gt["nonspace"] and gt["cjk"] / gt["nonspace"] >= 0.15)


def audit_model(model_dir: str, index: list[dict], gt_dir: str) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    for meta in index:
        sid = meta["sample_id"]
        gt_path = os.path.join(gt_dir, sid + ".md")
        pred_path = os.path.join(model_dir, sid + ".md")
        gt = char_counts(md_to_plain(read_text(gt_path)))
        missing = not os.path.exists(pred_path)
        pred = char_counts(md_to_plain(read_text(pred_path))) if not missing else char_counts("")
        cjk_page = is_cjk_page(meta, gt)
        ratio = (pred["chars"] / gt["chars"]) if gt["chars"] else None
        empty = pred["chars"] == 0
        zero_cjk = bool(cjk_page and not empty and pred["cjk"] == 0)
        over_2x = bool(gt["chars"] >= 50 and pred["chars"] > 2 * gt["chars"])
        very_short = bool(gt["chars"] >= 100 and pred["chars"] < 0.2 * gt["chars"])
        narration = bool(
            cjk_page
            and not empty
            and NARRATION_RE.search(md_to_plain(read_text(pred_path)))
        )
        rows.append(
            {
                "model": os.path.basename(model_dir),
                "sample_id": sid,
                "language": meta.get("language", ""),
                "gt_chars": gt["chars"],
                "gt_cjk": gt["cjk"],
                "out_chars": pred["chars"],
                "out_cjk": pred["cjk"],
                "out_latin": pred["latin"],
                "out_cyrillic": pred["cyrillic"],
                "length_ratio": "" if ratio is None else round(ratio, 6),
                "missing": int(missing),
                "empty": int(empty),
                "zero_cjk_on_cjk_page": int(zero_cjk),
                "over_2x": int(over_2x),
                "very_short": int(very_short),
                "narration_like": int(narration),
            }
        )

    cjk_rows = [r for r in rows if r["language"] in {"simplified_chinese", "traditional_chinese", "en_ch_mixed", "mixed"}]
    non_cjk_rows = [r for r in rows if r not in cjk_rows]
    simplified_rows = [r for r in rows if r["language"] == "simplified_chinese"]
    ratios_cjk = [r["length_ratio"] for r in cjk_rows if r["length_ratio"] != "" and r["gt_chars"]]
    ratios_non_cjk = [r["length_ratio"] for r in non_cjk_rows if r["length_ratio"] != "" and r["gt_chars"]]

    def median(values: list[float]) -> float | None:
        return round(statistics.median(values), 6) if values else None

    over_rows = [r for r in rows if r["over_2x"]]
    summary = {
        "model": os.path.basename(model_dir),
        "n_samples": len(rows),
        "missing": sum(r["missing"] for r in rows),
        "empty": sum(r["empty"] for r in rows),
        "cjk_pages": len(cjk_rows),
        "cjk_empty": sum(r["empty"] for r in cjk_rows),
        "cjk_zero_cjk": sum(r["zero_cjk_on_cjk_page"] for r in cjk_rows),
        "cjk_usable": sum(
            1 for r in cjk_rows if not r["missing"] and not r["empty"] and not r["zero_cjk_on_cjk_page"]
        ),
        "simplified_pages": len(simplified_rows),
        "simplified_empty": sum(r["empty"] for r in simplified_rows),
        "simplified_zero_cjk": sum(r["zero_cjk_on_cjk_page"] for r in simplified_rows),
        "simplified_usable": sum(
            1
            for r in simplified_rows
            if not r["missing"] and not r["empty"] and not r["zero_cjk_on_cjk_page"]
        ),
        "non_cjk_pages": len(non_cjk_rows),
        "median_length_ratio_cjk": median(ratios_cjk),
        "median_length_ratio_non_cjk": median(ratios_non_cjk),
        "over_2x_pages": len(over_rows),
        "over_2x_excess_chars": sum(r["out_chars"] - r["gt_chars"] for r in over_rows),
        "total_gt_chars": sum(r["gt_chars"] for r in rows),
        "total_out_chars": sum(r["out_chars"] for r in rows),
        "narration_like_pages": sum(r["narration_like"] for r in rows),
    }
    summary["total_length_ratio"] = (
        round(summary["total_out_chars"] / summary["total_gt_chars"], 6)
        if summary["total_gt_chars"]
        else None
    )
    summary["verdict"] = classify(summary)
    return rows, summary


def classify(s: dict) -> str:
    if s["cjk_pages"] and s["cjk_usable"] == 0:
        return "unusable_on_cjk"
    if s["missing"] or s["empty"]:
        return "incomplete"
    if s["cjk_zero_cjk"] > max(1, int(0.2 * s["cjk_pages"])):
        return "partially_unusable_on_cjk"
    if (
        s["total_length_ratio"] is not None
        and s["total_length_ratio"] >= 1.8
        and s["over_2x_pages"] > max(1, int(0.2 * s["n_samples"]))
    ):
        return "overlong_contaminated"
    return "usable_for_comparison"


def write_csv(path: str, rows: list[dict]) -> None:
    fields = list(rows[0].keys()) if rows else []
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_markdown(path: str, summaries: list[dict], args: argparse.Namespace) -> None:
    lines = [
        "# 输入审计摘要",
        "",
        "这一步发生在评分之前，只回答「这个输出能不能被当作该模型的中文解析结果来比较」。",
        "它不评价模型能力，也不产出排名。",
        "",
        "## 判据",
        "",
        "- `zero_cjk_on_cjk_page`：中文或中英混排页上，输出非空但汉字符数为 0。",
        "- `over_2x`：输出字符数超过真值 2 倍，且真值不少于 50 字。",
        "- `narration_like`：中文页输出出现英文图片描述、翻译或英文占比过半。",
        "- `cjk_usable`：中文页中，非空、未缺文件、且含至少一个汉字的页数。",
        "",
        "## 汇总",
        "",
        "| 模型 | 中文/混排页 | 中文页可用 | 空输出 | 零汉字 | 超长2倍 | 叙述式 | 总输出/真值 | 结论 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for s in summaries:
        lines.append(
            "| {model} | {cjk_pages} | {cjk_usable} | {empty} | {cjk_zero_cjk} | "
            "{over_2x_pages} | {narration_like_pages} | {ratio} | {verdict} |".format(
                ratio="—" if s["total_length_ratio"] is None else "%.2f×" % s["total_length_ratio"],
                **s,
            )
        )
    lines += [
        "",
        "### 简中页单独看",
        "",
        "| 模型 | 简中页 | 可用 | 空输出 | 非空但零汉字 |",
        "|---|---:|---:|---:|---:|",
    ]
    for s in summaries:
        lines.append(
            "| {model} | {simplified_pages} | {simplified_usable} | {simplified_empty} | "
            "{simplified_zero_cjk} |".format(**s)
        )
    lines += [
        "",
        "## 读法",
        "",
        "`unusable_on_cjk` 表示该输出在中文页上无法作为中文解析结果使用："
        "不是「识别得差」，而是没有进入可比较的状态。"
        "`overlong_contaminated` 表示输出混入了页面之外的生成内容，字符错误率会被插入项主导。"
        "这两类输出可以保留为「输入审计案例」，但不应进入「引擎中文能力排名」的主判定。",
        "",
        "复跑命令：",
        "",
        "```bash",
        "python tools/audit_inputs.py --gt %s --models %s --out %s" % (args.gt, args.models, args.out),
        "```",
        "",
    ]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def main() -> int:
    ap = argparse.ArgumentParser(description="评分前的输入审计")
    ap.add_argument("--gt", required=True, help="真值目录，需含 index.json")
    ap.add_argument("--models", required=True, help="模型输出父目录")
    ap.add_argument("--out", required=True, help="审计产物目录")
    ap.add_argument("--select-models", default=None, help="只审计指定模型，逗号分隔")
    args = ap.parse_args()

    index = load_index(args.gt)
    if args.select_models:
        names = [x.strip() for x in args.select_models.split(",") if x.strip()]
    else:
        names = sorted(
            d for d in os.listdir(args.models) if os.path.isdir(os.path.join(args.models, d))
        )
    if not names:
        raise SystemExit("没有找到模型目录")

    all_rows: list[dict] = []
    summaries: list[dict] = []
    for name in names:
        model_dir = os.path.join(args.models, name)
        rows, summary = audit_model(model_dir, index, args.gt)
        all_rows.extend(rows)
        summaries.append(summary)

    os.makedirs(args.out, exist_ok=True)
    write_csv(os.path.join(args.out, "input_audit.csv"), all_rows)
    with open(os.path.join(args.out, "input_audit_summary.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(summaries, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    write_markdown(os.path.join(args.out, "input_audit.md"), summaries, args)

    print("审计完成：%d 个模型，%d 条样本记录" % (len(summaries), len(all_rows)))
    for s in summaries:
        print(
            "  %-20s 中文页 %3d，可用 %3d，零汉字 %3d，超长2倍 %3d，结论 %s"
            % (
                s["model"],
                s["cjk_pages"],
                s["cjk_usable"],
                s["cjk_zero_cjk"],
                s["over_2x_pages"],
                s["verdict"],
            )
        )
    print("产物目录:", os.path.abspath(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
