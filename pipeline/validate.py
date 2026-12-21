"""Quality gate для protocol_extraction_agent.

Запуск:
    python pipeline/validate.py --metrics artifacts/metrics_gpt4o_mini_v0.1.json
    python pipeline/validate.py --metrics artifacts/metrics_rule_based_v0.1.json

Возвращает 0 (gate пройден) или 1 (заблокировано).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml


def load_thresholds(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def check_gate(metrics: dict[str, Any], t: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    checks: list[dict[str, Any]] = []

    def add(metric: str, value: float, op: str, threshold: float) -> None:
        passed = (value >= threshold) if op == ">=" else (value <= threshold)
        checks.append({"metric": metric, "value": value, "op": op, "threshold": threshold, "passed": passed})

    add("field_accuracy", metrics["field_accuracy"], ">=", t["field_accuracy_min"])
    add("exact_match_rate", metrics["exact_match_rate"], ">=", t["exact_match_rate_min"])
    add("hallucination_rate", metrics["hallucination_rate"], "<=", t["hallucination_rate_max"])
    add("invalid_handling_rate", metrics["invalid_handling_rate"], ">=", t["invalid_handling_rate_min"])

    return all(c["passed"] for c in checks), checks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metrics", required=True)
    ap.add_argument("--thresholds", default="thresholds.yaml")
    ap.add_argument("--out", default="artifacts")
    args = ap.parse_args()

    record = json.loads(Path(args.metrics).read_text(encoding="utf-8"))
    metrics = record["metrics"]
    thresholds = load_thresholds(args.thresholds)

    passed, checks = check_gate(metrics, thresholds)

    result = {
        "passed": passed,
        "predictor": record.get("predictor"),
        "predictor_version": record.get("predictor_version"),
        "eval_hash": record.get("eval_hash"),
        "git_commit": record.get("git_commit"),
        "checks": checks,
    }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"gate_{record.get('predictor', 'unknown')}.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())