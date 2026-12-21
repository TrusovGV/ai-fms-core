"""Подготовка и валидация eval-набора.

Запуск:
    python pipeline/prepare.py --eval eval/protocol_extraction/v1_0.jsonl --out artifacts
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REQUIRED_FIELDS = {"id", "input", "expected", "category"}
VALID_CATEGORIES = {"normal", "borderline", "invalid"}


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", required=True)
    ap.add_argument("--out", default="artifacts")
    args = ap.parse_args()

    path = Path(args.eval)
    if not path.exists():
        raise SystemExit(f"Eval-файл не найден: {path}")

    raw = path.read_text(encoding="utf-8")
    lines = [l for l in raw.splitlines() if l.strip()]
    cases: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_ids: set[str] = set()
    categories: dict[str, int] = {}

    for i, line in enumerate(lines, 1):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            errors.append(f"строка {i}: невалидный JSON — {e}")
            continue
        missing = REQUIRED_FIELDS - set(obj.keys())
        if missing:
            errors.append(f"строка {i}: отсутствуют поля {missing}")
            continue
        if obj["id"] in seen_ids:
            errors.append(f"строка {i}: дублирующийся id {obj['id']}")
            continue
        seen_ids.add(obj["id"])
        if obj["category"] not in VALID_CATEGORIES:
            errors.append(f"строка {i}: недопустимая категория {obj['category']}")
            continue
        categories[obj["category"]] = categories.get(obj["category"], 0) + 1
        cases.append(obj)

    if errors:
        print("Ошибки в eval-наборе:")
        for e in errors:
            print(" -", e)
        return 1

    eval_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    report = {
        "eval_path": str(path),
        "eval_hash": eval_hash,
        "n_cases": len(cases),
        "categories": categories,
        "git_commit": git_commit(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "prepare_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())