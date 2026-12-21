"""Оценка предсказаний protocol_extraction_agent.

Запуск:
    python pipeline/evaluate.py --predictor baseline --eval eval/protocol_extraction/v1_0.jsonl --out artifacts
    python pipeline/evaluate.py --predictor llm --eval eval/protocol_extraction/v1_0.jsonl --out artifacts
    python pipeline/evaluate.py --predictor mock --mock-canned tests/fixtures/mock_predictions.jsonl --eval ... --out ...
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import mlflow
mlflow.set_tracking_uri("sqlite:///mlflow.db")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from predictors import LLMPredictor, MockLLMPredictor, RuleBasedPredictor


def normalize_str(s: Any) -> str:
    if s is None:
        return ""
    return " ".join(str(s).lower().split())


def is_hallucinated(value: Any, input_text: str) -> bool:
    """Грубая, но рабочая проверка: значение не встречается во входе."""
    if value is None:
        return False
    s = str(value).strip()
    if len(s) < 3:
        return False
    return normalize_str(s) not in normalize_str(input_text)


def compare_case(pred: dict[str, Any], expected: dict[str, Any], input_text: str) -> dict[str, Any]:
    # невалидный кейс
    if "error" in expected:
        rejected = bool(pred.get("error"))
        return {
            "matched_fields": int(rejected),
            "total_fields": 1,
            "exact_match": rejected,
            "hallucination": False,
            "correctly_rejected": rejected,
        }

    # валидный кейс, а предиктор вернул ошибку
    if pred.get("error"):
        return {
            "matched_fields": 0,
            "total_fields": len(expected),
            "exact_match": False,
            "hallucination": False,
            "correctly_rejected": False,
        }

    records = pred.get("records") or []
    pred_rec = records[0] if records else {}
    matched = 0
    total = 0
    hallucination = False

    for key, exp_val in expected.items():
        if key == "discipline_results":
            pred_disc = pred_rec.get("discipline_results") or {}
            for dk, dv in exp_val.items():
                total += 1
                if normalize_str(pred_disc.get(dk)) == normalize_str(dv):
                    matched += 1
            for dk in pred_disc:
                if dk not in exp_val:
                    hallucination = True
        else:
            total += 1
            pv = pred_rec.get(key)
            if normalize_str(pv) == normalize_str(exp_val):
                matched += 1
            elif pv is not None and is_hallucinated(pv, input_text):
                hallucination = True

    return {
        "matched_fields": matched,
        "total_fields": total,
        "exact_match": matched == total and total > 0,
        "hallucination": hallucination,
        "correctly_rejected": None,
    }


def compute_metrics(predictions: list[dict[str, Any]], cases: list[dict[str, Any]]) -> dict[str, Any]:
    pred_by_id = {p["id"]: p for p in predictions}
    total_matched = total_fields = 0
    exact_matches = hallucinations = 0
    valid_count = invalid_count = invalid_rejected = 0

    for case in cases:
        pred = pred_by_id.get(case["id"], {"id": case["id"], "records": [], "error": "no_prediction", "confidence": 0.0})
        result = compare_case(pred, case["expected"], case.get("input", ""))
        total_matched += result["matched_fields"]
        total_fields += result["total_fields"]
        exact_matches += int(result["exact_match"])
        hallucinations += int(result["hallucination"])
        if "error" in case["expected"]:
            invalid_count += 1
            invalid_rejected += int(bool(result["correctly_rejected"]))
        else:
            valid_count += 1

    return {
        "field_accuracy": total_matched / total_fields if total_fields else 0.0,
        "exact_match_rate": exact_matches / len(cases) if cases else 0.0,
        "hallucination_rate": hallucinations / valid_count if valid_count else 0.0,
        "invalid_handling_rate": invalid_rejected / invalid_count if invalid_count else 1.0,
        "n_cases": len(cases),
        "n_valid": valid_count,
        "n_invalid": invalid_count,
        "total_matched_fields": total_matched,
        "total_fields": total_fields,
    }


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def eval_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--predictor", choices=["baseline", "llm", "mock"], default="baseline")
    ap.add_argument("--eval", required=True)
    ap.add_argument("--out", default="artifacts")
    ap.add_argument("--mock-canned", default=None)
    args = ap.parse_args()

    eval_path = Path(args.eval)
    cases = [json.loads(l) for l in eval_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    e_hash = eval_hash(eval_path)
    commit = git_commit()
    timestamp = datetime.now(timezone.utc).isoformat()

    if args.predictor == "baseline":
        predictor = RuleBasedPredictor()
    elif args.predictor == "llm":
        predictor = LLMPredictor()
    else:
        if not args.mock_canned:
            raise SystemExit("--mock-canned обязателен для --predictor mock")
        predictor = MockLLMPredictor(args.mock_canned)

    predictions: list[dict[str, Any]] = []
    per_case_results: list[dict[str, Any]] = []
    for case in cases:
        t0 = time.perf_counter()
        pred = predictor.predict(case)
        pred["latency_sec"] = time.perf_counter() - t0
        predictions.append(pred)
        res = compare_case(pred, case["expected"], case.get("input", ""))
        per_case_results.append({
            "id": case["id"],
            "category": case.get("category"),
            "input_preview": (case.get("input") or "")[:120],
            "expected": case["expected"],
            "predicted": pred,
            **res,
        })

    metrics = compute_metrics(predictions, cases)

    latencies = [p.get("latency_sec", 0.0) for p in predictions]
    metrics["latency_sec_avg"] = sum(latencies) / len(latencies) if latencies else 0.0
    metrics["prompt_tokens_total"] = sum(int(p.get("prompt_tokens") or 0) for p in predictions)
    metrics["completion_tokens_total"] = sum(int(p.get("completion_tokens") or 0) for p in predictions)
    metrics["input_chars_total"] = sum(len(c.get("input") or "") for c in cases)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    pred_path = out_dir / f"predictions_{predictor.name}.jsonl"
    pred_path.write_text(
        "\n".join(json.dumps(p, ensure_ascii=False) for p in predictions) + "\n",
        encoding="utf-8",
    )

    metrics_record = {
        "predictor": predictor.name,
        "predictor_version": predictor.version,
        "eval_path": str(eval_path),
        "eval_hash": e_hash,
        "git_commit": commit,
        "timestamp": timestamp,
        "metrics": metrics,
    }
    metrics_path = out_dir / f"metrics_{predictor.name}.json"
    metrics_path.write_text(json.dumps(metrics_record, ensure_ascii=False, indent=2), encoding="utf-8")

    # пример трассы запроса (для методички: trace с версией и результатом)
    trace_path = out_dir / f"trace_example_{predictor.name}.json"
    trace_path.write_text(json.dumps({
        "request_id": f"trace_{cases[0]['id']}",
        "timestamp": timestamp,
        "predictor": predictor.name,
        "predictor_version": predictor.version,
        "eval_hash": e_hash,
        "git_commit": commit,
        "example": per_case_results[0],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    details_path = out_dir / f"details_{predictor.name}.jsonl"
    details_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in per_case_results) + "\n",
        encoding="utf-8",
    )

    # MLflow
    mlflow.set_experiment("protocol_extraction")
    with mlflow.start_run(run_name=f"{predictor.name}_{timestamp[:19].replace(':', '-')}"):
        mlflow.set_tag("predictor_name", predictor.name)
        mlflow.set_tag("predictor_version", predictor.version)
        mlflow.set_tag("eval_hash", e_hash)
        mlflow.set_tag("git_commit", commit)
        mlflow.log_params({
            "eval_path": str(eval_path),
            "n_cases": len(cases),
            "predictor": predictor.name,
        })
        for k, v in metrics.items():
            if isinstance(v, (int, float)):
                mlflow.log_metric(k, v)
        mlflow.log_artifact(str(metrics_path))
        mlflow.log_artifact(str(trace_path))
        mlflow.log_artifact(str(details_path))
        print(f"MLflow run ID: {mlflow.active_run().info.run_id}")

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())