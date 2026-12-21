"""Адаптер модели для FastAPI."""
from __future__ import annotations

import os

from pipeline.predictors import LLMPredictor, RuleBasedPredictor


class ModelAdapter:
    def __init__(self) -> None:
        backend = os.getenv("MODEL_BACKEND", "llm").lower()
        if backend == "rule_based":
            self.predictor = RuleBasedPredictor()
        else:
            try:
                self.predictor = LLMPredictor()
            except RuntimeError:
                # управляемый деградированный режим, если ключ не задан
                self.predictor = RuleBasedPredictor()

        self.name = self.predictor.name
        self.version = os.getenv("MODEL_VERSION", self.predictor.version)

    def predict(self, text: str, request_id: str) -> dict:
        case = {"id": request_id, "input": text}
        result = self.predictor.predict(case)
        return {
            "request_id": request_id,
            "model": self.name,
            "model_version": self.version,
            "result": result,
        }