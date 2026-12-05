"""生成输入与依赖冻结清单（只读，不修改任何数据）。

用法：
    python tools/freeze_manifest.py --out ../04_实验产物/20261204_首批提升/输入冻结清单.json
"""

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ENTRIES = [
    "data/validation200/gt",
    "data/validation200/models_out",
    "data/validation200/selection.json",
    "data/validation200/model_versions.json",
    "data/validation200/public_outputs_info.json",
    "data/validation200/image_downloads.json",
    "data/validation200/upstream_info.json",
    "src",
    "requirements-test.txt",
]


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _iter_files(path):
    for p in path.rglob("*"):
        if not p.is_file():
            continue
        if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
            continue
        yield p


def digest_dir(path):
    """对目录内所有文件按相对路径排序后计算聚合摘要。"""
    files = sorted(_iter_files(path))
    h = hashlib.sha256()
    total = 0
    for p in files:
        rel = p.relative_to(path).as_posix()
        h.update(rel.encode("utf-8") + b"\0" + sha256_file(p).encode("ascii") + b"\n")
        total += p.stat().st_size
    return {"files": len(files), "bytes": total, "sha256": h.hexdigest()}


def describe(path):
    rel = path.relative_to(ROOT).as_posix()
    if path.is_dir():
        entry = {"path": rel, "type": "dir", **digest_dir(path)}
        children = {}
        for child in sorted(p for p in path.iterdir() if p.is_dir()):
            children[child.name] = digest_dir(child)
        if children:
            entry["children"] = children
        return entry
    return {"path": rel, "type": "file", "files": 1,
            "bytes": path.stat().st_size, "sha256": sha256_file(path)}


def declared_versions():
    req = ROOT / "requirements-test.txt"
    versions = {}
    for line in req.read_text(encoding="utf-8").splitlines():
        name = line.strip().split("==")[0]
        if not name:
            continue
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def git_state():
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True,
                               text=True, check=True).stdout.strip()
        return {"head": head, "dirty": bool(dirty)}
    except (OSError, subprocess.CalledProcessError):
        return {"head": None, "dirty": None, "note": "当前目录不是 git 仓库或 git 不可用"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    entries, missing = [], []
    for rel in ENTRIES:
        path = ROOT / rel
        if not path.exists():
            missing.append(rel)
            continue
        entries.append(describe(path))

    manifest = {
        "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
        },
        "git": git_state(),
        "dependencies_declared": (ROOT / "requirements-test.txt").read_text(encoding="utf-8").splitlines(),
        "dependencies_installed": declared_versions(),
        "entries": entries,
        "missing": missing,
    }

    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已写入", out)
    for entry in entries:
        print("%-38s files=%-4d bytes=%-9d %s" % (
            entry["path"], entry["files"], entry["bytes"], entry["sha256"][:16]))
    if missing:
        print("缺失条目：", ", ".join(missing))


if __name__ == "__main__":
    main()