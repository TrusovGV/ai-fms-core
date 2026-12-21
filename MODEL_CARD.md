# MODEL CARD — protocol_extraction_agent

## Идентификация

- **Название модели-кандидата:** `ollama_qwen2_5_3b_v0.1` (версия предиктора 0.1.0)
- **Базовая LLM:** Qwen2.5 3B Instruct, локальный запуск через Ollama (`qwen2.5:3b`)
- **Baseline для сравнения:** `rule_based_v0.1` (предиктор на регулярных выражениях)
- **Задача:** экстракция полей из протоколов (agent: protocol_extraction)
- **Датасет оценки:** `eval/protocol_extraction/v1_1.jsonl`, 17 кейсов (15 валидных + 2 невалидных), eval_hash `f55f6ee52072`

## Детали вызова

- Ключевые параметры: `temperature = 0.0`, JSON-mode (формат ответа — JSON)
- Промпт: `prompts/protocol_extraction/v0.1.txt`
- Резервный путь (fallback): при недоступности LLM адаптер переключается на `RuleBasedPredictor` — состояние видно через `/version`
- Поведение при невалидном входе: вход отклоняется с понятной ошибкой (`invalid_handling_rate = 1.0`)

## Результаты оценки (датасет v1_1, штатные пороги)

| Метрика | Baseline (rule_based) | LLM (qwen2.5:3b) | Порог gate |
|---|---|---|---|
| field_accuracy | 0.8548 | **0.9925** | >= 0.85 |
| exact_match_rate | 0.8235 | **0.9412** | >= 0.5 |
| hallucination_rate | 0.0 | 0.0 | = 0 |
| invalid_handling_rate | 1.0 | 1.0 | >= 1.0 |
| Полей совпало | 106/124 | 132/133 | — |
| Средняя латентность на кейс | ~0.0001 c | ~3.4 c | — |
| Токены (prompt / completion) | — | 15666 / 1959 | — |

Артефакты: `artifacts/metrics_ollama_qwen2_5_3b_v0.1.json`, `artifacts/gate_ollama_qwen2_5_3b_v0.1.json` (passed: true), `artifacts/details_ollama_qwen2_5_3b_v0.1.jsonl`.

## Quality gate и история

- Пороги заданы в `thresholds.yaml`: field_accuracy >= 0.85, exact_match_rate >= 0.5, hallucination_rate = 0, invalid_handling_rate >= 1.0.
- Демонстрация блокировки: прогон с временным порогом `field_accuracy_min: 1.01` — gate вернул `passed: false`, код возврата 1, артефакт `artifacts/blocked_run.txt`.
- Замечание: baseline ожиданий составителей не оправдал — на датасете он дал 0.8548 (прогноз был 0.6–0.75), поэтому блокировка демонстрировалась искусственно поднятым порогом.
- Итог: LLM-кандидат прошёл gate по всем четырём проверкам при штатных порогах.

## Ограничения

- Датасет небольшой (17 кейсов) — метрики не экстраполируются на генеральную совокупность без расширения выборки.
- Локальная модель 3B: качество выше регулярных выражений, но латентность ~3.4 с на кейс против микросекунд у baseline.
- Прогон выполнялся на фиксированном снапшоте датасета (`eval_hash f55f6ee52072`).

## Как воспроизвести

**Нативный запуск в WSL (основной, IP не нужен):**

```bash
source .venv-airflow-linux/bin/activate
python pipeline/run_pipeline.py --predictor llm --eval eval/protocol_extraction/v1_1.jsonl
```

Ollama при этом доступна через `http://localhost:11434/v1`.

**Docker:**

```bash
docker build -t ai-fms-protocol:v0.1 -f Dockerfile.dockerfile .

docker run -d -p 8000:8000 --env-file .env \
  -v "$(pwd)/artifacts:/app/artifacts" \
  -e OLLAMA_BASE_URL=http://$(hostname -I | awk '{print $1}'):11434/v1 \
  -e OLLAMA_MODEL=qwen2.5:3b \
  -e MODEL_BACKEND=llm \
  --name ai-fms-api ai-fms-protocol:v0.1

curl -s http://127.0.0.1:8000/version; echo
# Ожидается: {"model":"ollama_qwen2_5_3b_v0.1","model_version":"0.1.0"}
```

**Важно про IP:** `OLLAMA_BASE_URL` для Docker берётся как `http://$(hostname -I | awk '{print $1}'):11434/v1`; значение непостоянно и меняется после перезапуска WSL. Запасной вариант — нативный запуск FastAPI в WSL с `http://localhost:11434/v1` (loopback работает всегда).
