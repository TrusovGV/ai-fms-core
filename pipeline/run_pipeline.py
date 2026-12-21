"""Оркестрация шагов prepare → evaluate → validate → publish.

Запуск:
    python pipeline/run_pipeline.py --predictor baseline --eval eval/protocol_extraction/v1_0.jsonl
    python pipeline/run_pipeline.py --predictor llm --eval ...
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def run(cmd: list[str]) -> int:
    print(">>", " ".join(cmd))
    return subprocess.call(cmd)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--predictor", choices=["baseline", "llm", "mock"], default="baseline")
    ap.add_argument("--eval", required=True)
    ap.add_argument("--out", default="artifacts")
    ap.add_argument("--mock-canned", default=None)
    args = ap.parse_args()

    base = [sys.executable]

    # 1. prepare
    rc = run(base + ["pipeline/prepare.py", "--eval", args.eval, "--out", args.out])
    if rc != 0:
        print("prepare failed")
        return rc

    # 2. evaluate
    eval_cmd = base + ["pipeline/evaluate.py", "--predictor", args.predictor, "--eval", args.eval, "--out", args.out]
    if args.predictor == "mock" and args.mock_canned:
        eval_cmd += ["--mock-canned", args.mock_canned]
    rc = run(eval_cmd)
    if rc != 0:
        print("evaluate failed")
        return rc

    # 3. validate
    metrics_path = Path(args.out) / f"metrics_{'rule_based_v0.1' if args.predictor == 'baseline' else 'ollama_qwen2.5_v0.1'}.json"
    if not metrics_path.exists():
        # fallback: ищем последний metrics_*.json
        candidates = sorted(Path(args.out).glob("metrics_*.json"), key=lambda p: p.stat().st_mtime)
        if not candidates:
            print("metrics_*.json не найден в", args.out)
            return 1
        metrics_path = candidates[-1]
        print(f"Использую metrics: {metrics_path}")
    rc = run(base + ["pipeline/validate.py", "--metrics", str(metrics_path), "--out", args.out])
    if rc != 0:
        print("GATE BLOCKED — publish skipped")
        return rc

    # 4. publish
    rc = run(base + ["pipeline/publish.py", "--metrics", str(metrics_path)])
    if rc != 0:
        print("publish failed")
        return rc

    print("Pipeline completed successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())