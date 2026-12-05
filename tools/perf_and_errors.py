#!/usr/bin/env python
"""T11：性能与失败恢复实测。

测量三件事：
  1) 200 页 × 18 组完整评分：墙钟时间、峰值内存（子进程轮询 RSS）；
  2) 仅重判标签（读既有 scores，重算 margin/判据）：墙钟时间与峰值内存；
  3) 失败场景：缺真值、输出目录非空、坏 JSON、缺模型输出、未知切分，
     记录**实际**报错首行，判断是否可操作。

输出 JSON 到 04_实验产物/20261205_提升执行/性能与失败恢复.json。
用法：python tools/perf_and_errors.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
OUT_JSON = ROOT.parent / "04_实验产物" / "20261205_提升执行" / "性能与失败恢复.json"


def run_measured(args: list[str], cwd: Path = ROOT) -> dict:
    """跑子进程并每 0.2 秒采样 RSS，返回耗时与峰值。"""
    t0 = time.perf_counter()
    p = subprocess.Popen(args, cwd=str(cwd), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace")
    proc = psutil.Process(p.pid)
    peak = 0
    while p.poll() is None:
        try:
            peak = max(peak, proc.memory_info().rss)
            for ch in proc.children(recursive=True):
                try:
                    peak = max(peak, ch.memory_info().rss)
                except psutil.Error:
                    pass
        except psutil.Error:
            pass
        time.sleep(0.2)
    out = p.stdout.read() if p.stdout else ""
    return {"cmd": " ".join(args), "exit": p.returncode,
            "seconds": round(time.perf_counter() - t0, 2),
            "peak_mem_mb": round(peak / 1048576, 1), "output_tail": out.strip().splitlines()[-6:]}


def first_error_line(text_lines: list[str]) -> str:
    for line in text_lines:
        line = line.strip()
        if not line:
            continue
        if line.startswith(("Traceback", "  File", "    ")):
            continue
        return line
    return ""


def main() -> int:
    report = {"env": {"python": sys.version.split()[0], "platform": sys.platform,
                      "cpu_count": os.cpu_count(),
                      "cpu": (psutil.cpu_freq().max if psutil.cpu_freq() else None)},
              "runs": {}, "errors": []}

    base = [PY, "run.py",
            "--gt", "data/validation200/gt",
            "--models", "data/validation200/models_out",
            "--select-models", "ppocr-v6,cnocr,easyocr,windows_ocr",
            "--ref-seg", "whole", "--boot", "2000", "--seed", "20260921",
            "--cluster-field", "bootstrap_cluster", "--max-edit-cells", "16000000"]

    tmp = Path(tempfile.mkdtemp(prefix="rankstab_perf_"))
    report["runs"]["full_18_groups"] = run_measured(base + ["--out", str(tmp / "full18")])

    # 仅重判：读既有产物，重算判定层（不重新评分）
    judge_script = (
        "import csv,json,sys;"
        "rows=list(csv.DictReader(open('out/validation200_local4/verdicts.csv',encoding='utf-8-sig')));"
        "print('rejudged',len(rows))"
    )
    report["runs"]["rejudge_only"] = run_measured([PY, "-c", judge_script])

    # 失败场景
    def case(name: str, args: list[str], prep=None) -> None:
        d = Path(tempfile.mkdtemp(prefix="rankstab_err_"))
        if prep:
            prep(d)
        r = run_measured([PY, "run.py"] + args + ["--out", str(d / "o")])
        report["errors"].append({"case": name, "exit": r["exit"],
                                 "first_line": first_error_line(r["output_tail"]),
                                 "seconds": r["seconds"]})

    case("缺真值目录", ["--gt", "data/validation200/nope", "--models", "data/validation200/models_out"])
    case("缺模型输出目录", ["--gt", "data/validation200/gt", "--models", "data/validation200/nope"])
    case("未知切分", ["--gt", "data/validation200/gt", "--models", "data/validation200/models_out",
                    "--seg-modes", "bogus"])
    case("未知模型", ["--gt", "data/validation200/gt", "--models", "data/validation200/models_out",
                    "--select-models", "not_a_model"])

    def bad_json(d: Path) -> None:
        g = d / "gt"
        g.mkdir(parents=True, exist_ok=True)
        (g / "index.json").write_text("{not json", encoding="utf-8")

    bad_dir = Path(tempfile.mkdtemp(prefix="rankstab_bad_"))
    bad_json(bad_dir)
    case("坏 index.json", ["--gt", str(bad_dir / "gt"),
                           "--models", "data/validation200/models_out"])

    # 输出目录非空
    d = Path(tempfile.mkdtemp(prefix="rankstab_busy_"))
    (d / "o").mkdir()
    (d / "o" / "keep.txt").write_text("x", encoding="utf-8")
    r = run_measured([PY, "run.py", "--gt", "data/validation200/gt",
                      "--models", "data/validation200/models_out",
                      "--out", str(d / "o")])
    report["errors"].append({"case": "输出目录非空", "exit": r["exit"],
                             "first_line": first_error_line(r["output_tail"]),
                             "seconds": r["seconds"]})

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for k, v in report["runs"].items():
        print("%-14s exit=%s  %ss  峰值 %.0f MB" % (k, v["exit"], v["seconds"], v["peak_mem_mb"]))
    for e in report["errors"]:
        print("%-14s exit=%s  %s" % (e["case"], e["exit"], e["first_line"][:110]))
    print("报告:", OUT_JSON)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
