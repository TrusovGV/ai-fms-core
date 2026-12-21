"""Регистрация выбранной версии агента в MLflow Model Registry.

Запуск:
    python pipeline/publish.py --metrics artifacts/metrics_ollama_qwen2.5_v0.1.json
    python pipeline/publish.py --metrics ... --model-name protocol_extraction_agent --alias production
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mlflow
from mlflow import MlflowClient
mlflow.set_tracking_uri("sqlite:///mlflow.db")


class LLMAgentModel(mlflow.pyfunc.PythonModel):
    """PyFunc-обёртка для LLMPredictor, чтобы зарегистрировать агента в Registry."""

    def __init__(self, predictor_name: str):
        self.predictor_name = predictor_name

    def predict(self, context, model_input, params=None):
        from pipeline.predictors import LLMPredictor
        predictor = LLMPredictor()
        results = []
        for _, row in model_input.iterrows():
            case = {"id": row.get("id", "unknown"), "input": row.get("input", "")}
            results.append(predictor.predict(case))
        return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metrics", required=True)
    ap.add_argument("--model-name", default="protocol_extraction_agent")
    ap.add_argument("--alias", default="production")
    args = ap.parse_args()

    record = json.loads(Path(args.metrics).read_text(encoding="utf-8"))
    metrics = record["metrics"]
    predictor_name = record.get("predictor", "unknown")
    predictor_version = record.get("predictor_version", "unknown")

    mlflow.set_experiment("protocol_extraction")

    with mlflow.start_run(run_name=f"publish_{predictor_name}"):
        mlflow.log_params({
            "predictor_name": predictor_name,
            "predictor_version": predictor_version,
            "eval_hash": record.get("eval_hash", "unknown"),
            "git_commit": record.get("git_commit", "unknown"),
        })
        for k, v in metrics.items():
            if isinstance(v, (int, float)):
                mlflow.log_metric(k, v)

        # регистрируем модель
        try:
            model_info = mlflow.pyfunc.log_model(
                name="agent",
                python_model=LLMAgentModel(predictor_name),
                registered_model_name=args.model_name,
            )
        except TypeError:
            model_info = mlflow.pyfunc.log_model(
                artifact_path="agent",
                python_model=LLMAgentModel(predictor_name),
                registered_model_name=args.model_name,
            )
        mlflow.log_artifact(str(Path(args.metrics).parent / f"predictions_{predictor_name}.jsonl"))

    # ставим alias на новую версию
    client = MlflowClient()
    versions = client.search_model_versions(f"name='{args.model_name}'")
    latest_version = max(versions, key=lambda v: int(v.version))
    client.set_registered_model_alias(args.model_name, args.alias, latest_version.version)
    client.set_model_version_tag(args.model_name, latest_version.version, "predictor_name", predictor_name)
    client.set_model_version_tag(args.model_name, latest_version.version, "eval_hash", record.get("eval_hash", "unknown"))

    print(json.dumps({
        "model_name": args.model_name,
        "version": latest_version.version,
        "alias": args.alias,
        "run_id": model_info.run_id,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())