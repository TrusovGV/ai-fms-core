"""FastAPI-сервис для protocol_extraction_agent."""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.model_adapter import ModelAdapter

app = FastAPI(title="AI-FMS protocol extraction", version="0.1.0")
adapter = ModelAdapter()
LOG_PATH = Path("artifacts/api_requests.jsonl")


class PredictRequest(BaseModel):
    text: str = Field(..., max_length=5000)


def log_request(record: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/version")
def version() -> dict:
    return {"model": adapter.name, "model_version": adapter.version}


@app.post("/predict")
def predict(req: PredictRequest) -> dict:
    request_id = str(uuid.uuid4())
    t0 = time.perf_counter()
    status = 200
    error = None
    try:
        if not req.text or not req.text.strip():
            raise HTTPException(status_code=400, detail="empty input")

        out = adapter.predict(req.text, request_id)
        result = out["result"]
        if result.get("error") and not result.get("records"):
            err = str(result["error"])
            code = 502 if err.startswith("llm_error") else 400
            raise HTTPException(status_code=code, detail=err)
        return out
    except HTTPException as e:
        status = e.status_code
        error = str(e.detail)
        raise
    except Exception:
        status = 500
        error = "internal_model_error"
        raise HTTPException(status_code=500, detail="internal model error")
    finally:
        log_request({
            "request_id": request_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "latency_sec": round(time.perf_counter() - t0, 4),
            "status": status,
            "error": error,
            "model": adapter.name,
            "model_version": adapter.version,
            "input_chars": len(req.text or ""),
        })