"""DAG: protocol_extraction_pipeline.

Шаги:
  prepare -> evaluate -> validate -> publish
publish выполняется только если validate вернул код 0.
"""
from __future__ import annotations

import subprocess
from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

PROJECT_ROOT = "/mnt/g/Герман/Докторская ДПН/Репозиторий/ai-fms-core"
EVAL_PATH = f"{PROJECT_ROOT}/eval/protocol_extraction/v1_1.jsonl"
ARTIFACTS = f"{PROJECT_ROOT}/artifacts"
PYTHON = f"{PROJECT_ROOT}/.venv-airflow-linux/bin/python"


def run_cmd(args: list[str]) -> int:
    print(">>", " ".join(args))
    return subprocess.call(args, cwd=PROJECT_ROOT)


def prepare() -> None:
    rc = run_cmd([PYTHON, "pipeline/prepare.py", "--eval", EVAL_PATH, "--out", ARTIFACTS])
    if rc != 0:
        raise RuntimeError(f"prepare failed with code {rc}")


def evaluate() -> None:
    rc = run_cmd([PYTHON, "pipeline/evaluate.py", "--predictor", "llm", "--eval", EVAL_PATH, "--out", ARTIFACTS])
    if rc != 0:
        raise RuntimeError(f"evaluate failed with code {rc}")


def validate() -> None:
    # берём самый свежий metrics_*.json
    from pathlib import Path
    candidates = sorted(Path(ARTIFACTS).glob("metrics_*.json"), key=lambda p: p.stat().st_mtime)
    if not candidates:
        raise RuntimeError("metrics_*.json not found")
    metrics_path = candidates[-1]
    rc = run_cmd([PYTHON, "pipeline/validate.py", "--metrics", str(metrics_path), "--out", ARTIFACTS])
    if rc != 0:
        raise RuntimeError("GATE BLOCKED: validate returned non-zero")


def publish() -> None:
    from pathlib import Path
    candidates = sorted(Path(ARTIFACTS).glob("metrics_*.json"), key=lambda p: p.stat().st_mtime)
    metrics_path = candidates[-1]
    rc = run_cmd([PYTHON, "pipeline/publish.py", "--metrics", str(metrics_path)])
    if rc != 0:
        raise RuntimeError(f"publish failed with code {rc}")


with DAG(
    dag_id="protocol_extraction_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule=None,          # ручной запуск
    catchup=False,
    tags=["ai-fms", "protocol_extraction"],
) as dag:
    t_prepare = PythonOperator(task_id="prepare", python_callable=prepare)
    t_evaluate = PythonOperator(task_id="evaluate", python_callable=evaluate)
    t_validate = PythonOperator(task_id="validate", python_callable=validate)
    t_publish = PythonOperator(task_id="publish", python_callable=publish)

    t_prepare >> t_evaluate >> t_validate >> t_publish