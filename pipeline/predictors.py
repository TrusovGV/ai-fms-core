"""Адаптеры моделей для protocol_extraction_agent.

Три реализации с общим интерфейсом:
- RuleBasedPredictor — baseline (rule-based парсер, без реального inference);
- LLMPredictor        — candidate (GPT-4o-mini через API, реальный inference);
- MockLLMPredictor    — подменяемый адаптер для тестов и CI (без сетевых вызовов).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

class BasePredictor:
    name: str = "base"
    version: str = "0.0.0"

    def predict(self, case: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class RuleBasedPredictor(BasePredictor):
    """Baseline: регулярные выражения. Допустим как baseline, но не как финальное решение."""

    name = "rule_based_v0.1"
    version = "0.1.0"

    _DISCIPLINE_PATTERNS = {
        "swimming_100m": r"плавание\s*100\s*м:\s*([\d:.]+)",
        "run_60m": r"бег\s*60\s*м:\s*([\d.]+)",
        "run_1000m": r"бег\s*1000\s*м:\s*([\d:.]+)",
        "run_2000m": r"бег\s*2000\s*м:\s*([\d:.]+)",
        "shooting": r"стрельба:\s*(\d+)",
    }

    def predict(self, case: dict[str, Any]) -> dict[str, Any]:
        text = (case.get("input") or "").strip()
        if not text:
            return {"id": case["id"], "records": [], "error": "empty_input", "confidence": 0.0}
        if "протокол" not in text.lower():
            return {"id": case["id"], "records": [], "error": "not_a_protocol", "confidence": 0.0}
        rec = self._extract(text)
        if not rec:
            return {"id": case["id"], "records": [], "error": "no_valid_records", "confidence": 0.0}
        return {"id": case["id"], "records": [rec], "error": None, "confidence": 1.0}

    def _extract(self, text: str) -> dict[str, Any]:
        rec: dict[str, Any] = {}
        m = re.search(r"(\d+)\s*место\s*[—-]\s*([А-ЯЁа-яё]+(?:[\-\s][А-ЯЁа-яё]+)*)", text)
        if m:
            rec["place"] = int(m.group(1))
            rec["athlete_name"] = m.group(2).strip()
        m = re.search(r",\s*([А-ЯЁA-Z][А-ЯЁа-яёA-Za-z]*)\s*,", text)
        if m:
            rec["organization"] = m.group(1).strip()
        m = re.search(r",\s*(КМС|МС|I|б/р)\s*,", text)
        if m:
            rec["rank"] = m.group(1).strip()
        m = re.search(r"сумма\s*(\d+)", text)
        if m:
            rec["total_points"] = int(m.group(1))
        disc: dict[str, Any] = {}
        for key, pattern in self._DISCIPLINE_PATTERNS.items():
            mm = re.search(pattern, text)
            if mm:
                disc[key] = int(mm.group(1)) if key == "shooting" else mm.group(1)
        if disc:
            rec["discipline_results"] = disc
        return rec


class LLMPredictor(BasePredictor):
    """Candidate: локальная Ollama (qwen2.5:3b) через OpenAI-совместимый API."""

    name = "ollama_qwen2_5_3b_v0.1"
    version = "0.1.0"

    def __init__(self, model: str | None = None, api_key: str | None = None):
        ollama_url = os.environ.get("OLLAMA_BASE_URL")
        self.model = model or os.environ.get("OLLAMA_MODEL", "deepseek-chat")
        self.api_key = api_key or os.environ.get("DEEPSEEK_API_KEY") or "local"
        from openai import OpenAI
        self.client = OpenAI(
            api_key=self.api_key,
            base_url=ollama_url or "https://api.deepseek.com",
        )
        if ollama_url:
            self.name = "ollama_" + self.model.replace(":", "_").replace(".", "_") + "_v0.1"

    @staticmethod
    def _parse_json(content: str) -> dict:
        content = (content or "").strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\s*", "", content)
            content = re.sub(r"\s*```$", "", content)
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            start, end = content.find("{"), content.rfind("}")
            if start != -1 and end > start:
                return json.loads(content[start:end + 1])
            raise

    def predict(self, case: dict[str, Any]) -> dict[str, Any]:
        text = (case.get("input") or "").strip()
        if not text:
            return {"id": case["id"], "records": [], "error": "empty_input",
                    "confidence": 0.0, "prompt_tokens": 0, "completion_tokens": 0}

        prompt = self._load_prompt()
        try:
            kwargs = dict(
                model=self.model,
                temperature=0.0,
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text},
                ],
            )
            try:
                resp = self.client.chat.completions.create(
                    response_format={"type": "json_object"}, **kwargs
                )
            except Exception:
                # fallback, если конкретная сборка Ollama не принимает response_format
                resp = self.client.chat.completions.create(**kwargs)

            content = resp.choices[0].message.content or "{}"
            data = self._parse_json(content)
            usage = getattr(resp, "usage", None)
            pt = getattr(usage, "prompt_tokens", 0) if usage else 0
            ct = getattr(usage, "completion_tokens", 0) if usage else 0
        except Exception as e:
            return {"id": case["id"], "records": [], "error": f"llm_error: {e}",
                    "confidence": 0.0, "prompt_tokens": 0, "completion_tokens": 0}

        if data.get("error"):
            return {"id": case["id"], "records": [], "error": data["error"],
                    "confidence": 0.0, "prompt_tokens": pt, "completion_tokens": ct}

        records = data.get("records") or []
        return {"id": case["id"], "records": records, "error": None, "confidence": 0.95,
                "prompt_tokens": pt, "completion_tokens": ct}

    @staticmethod
    def _load_prompt() -> str:
        p = Path(__file__).resolve().parent.parent / "prompts" / "protocol_extraction" / "v0.1.txt"
        return p.read_text(encoding="utf-8")


class MockLLMPredictor(BasePredictor):
    """Подменяемый адаптер для тестов и CI. Возвращает заранее записанные ответы."""

    name = "mock_llm"
    version = "test"

    def __init__(self, canned_path: str):
        with open(canned_path, encoding="utf-8") as f:
            self.responses: dict[str, dict[str, Any]] = {json.loads(l)["id"]: json.loads(l) for l in f}

    def predict(self, case: dict[str, Any]) -> dict[str, Any]:
        return self.responses.get(case["id"], {"id": case["id"], "records": [], "error": "no_mock_response", "confidence": 0.0})