# Паспорт проекта — AI-FMS protocol extraction lifecycle


## 1. Задача, пользователь, вариант, версия

- **Задача:** извлечение структурированных записей из текстовых протоколов соревнований по полиатлону (место, ФИО, организация, разряд, результаты по дисциплинам, сумма баллов) и отбраковка невалидных входов.
- **Пользователь:** президент / ответственный секретарь Московской федерации полиатлона (сценарий AI-FMS).
- **Вариант:** Б — внешний endpoint, заменённый на локальный OpenAI-совместимый endpoint Ollama (`qwen2.5:3b`) из-за отсутствия бесплатного доступа к платному API.
- **Версия проекта:** 0.1.0.
- **Baseline:** `rule_based_v0.1` (регулярные выражения).
- **Кандидат:** `ollama_qwen2_5_3b_v0.1` (Qwen2.5 3B Instruct через Ollama, temperature=0.0, JSON-mode).


## 2. Репозиторий, версии, происхождение

- **Репозиторий:** https://github.com/<username>/ai-fms-core (заполнить после push)
- **Commit (код и eval):** `b755a26f9d276e185046e2adafcd162097a8066f`
- **Commit артефактов финального прогона:** `7ec1a76`
- **Python:** 3.14.4 (`.venv-airflow-linux` в WSL2 Ubuntu)
- **Eval-набор:** `eval/protocol_extraction/v1_1.jsonl`, 17 кейсов (10 normal, 5 borderline, 2 invalid), SHA-256 префикс: `f55f6ee52072`
- **Модель:** `qwen2.5:3b` через Ollama (`http://localhost:11434/v1`)
- **Промпт:** `prompts/protocol_extraction/v0.1.txt` (версия 0.1)
- **Пороги:** `thresholds.yaml` (`field_accuracy_min=0.85`, `exact_match_rate_min=0.5`, `hallucination_rate_max=0.0`, `invalid_handling_rate_min=1.0`)


## 3. Метрики, порог, baseline/кандидат, ошибки

Главная метрика: `field_accuracy`. Порог выпуска: ≥ 0.85.

| Метрика | Baseline (`rule_based_v0.1`) | Кандидат (`ollama_qwen2_5_3b_v0.1`) | Порог |
|---|---|---|---|
| `field_accuracy` | 0.8548 (106/124) | **0.9925 (132/133)** | ≥ 0.85 |
| `exact_match_rate` | 0.8235 (14/17) | **0.9412 (16/17)** | ≥ 0.5 |
| `hallucination_rate` | 0.0 | 0.0 | = 0 |
| `invalid_handling_rate` | 1.0 | 1.0 | ≥ 1.0 |
| `latency_sec_avg` | ~0.0001 | 3.2638 | — |
| Токены prompt/completion | — | 15666 / 1959 | — |
| Gate | passed (под штатным 0.85) | **passed: true** | — |

**Два разобранных ошибочных случая:**
1. **Baseline на `proto_h_002`** (табличный формат через `|`, без слова «Протокол»): rule-based вернул `not_a_protocol`, так как проверка требует наличие слова «протокол»; в результате 0 из 9 полей. Кандидат LLM извлёк поля корректно. Вывод: регулярный baseline хрупок к альтернативному форматированию.
2. **LLM на `proto_h_003`** (`Петрова Мария (МиФ)`): модель вернула `athlete_name = "Петрова Мария (МиФ)"` и `organization = "(МиФ)"` вместо разделения ФИО и организации без скобок. Причина: в промпте не было явного правила про скобки вокруг организации; в `v0.1.txt` добавлено правило про скобки и альтернативные разделители, но на текущем прогоне модель всё ещё склеила поля. Это единичная ошибка (1 из 133 полей), на общую `field_accuracy` не влияет критично.

**Демонстрация блокировки gate:** поскольку baseline дал 0.8548 и формально прошёл штатный порог 0.85, блокировка показана на временно поднятом пороге `field_accuracy_min: 1.01` (см. `artifacts/blocked_run.txt`): `validate` вернул `passed: false`, код 1, `publish` не выполнялся.

## 4. MLflow и Registry

- **Experiment:** `protocol_extraction` (tracking URI: `sqlite:///mlflow.db`)
- **Run evaluate (LLM, финальный):** `5e57ee335d9d4a0e98847e27afd3e87d`
- **Run publish (LLM, финальный):** `bdafcbab84ae4a8e9ac932be814e6b29`
- **Model Registry:** `protocol_extraction_agent`, версия **6**, alias **`production`**
- **Артефакты:** `artifacts/metrics_ollama_qwen2_5_3b_v0.1.json`, `artifacts/gate_ollama_qwen2_5_3b_v0.1.json`, `artifacts/trace_example_ollama_qwen2_5_3b_v0.1.json`, `artifacts/prepare_report.json`
- **Trace/лог запроса:** `trace_example_ollama_qwen2_5_3b_v0.1.json` + `artifacts/api_requests.jsonl` (request_id, latency_sec, status, model_version, input_chars)


## 5. Pipeline и Airflow

- **Шаги:** `prepare → evaluate → validate → publish` (`pipeline/run_pipeline.py`)
- **DAG:** `protocol_extraction_pipeline` (`dags/protocol_extraction_dag.py`)
- **Успешный запуск:** все 4 задачи `success` в Airflow UI (скриншот в `artifacts/screenshots/`).
- **Заблокированный запуск:** при временном `field_accuracy_min=1.01` задача `validate` падает, `publish` в состоянии `upstream_failed`; после возврата 0.85 DAG снова зелёный.
- **Повторный запуск:** создаёт новый MLflow run, не перезаписывает существующие артефакты (проверено повторным прогоном).


## 6. API, Docker, тесты, CI, smoke-test

- **API:** FastAPI (`app/main.py`), маршруты:
  - `GET /health` → 200 `{"status":"ok"}`
  - `GET /version` → `{"model":"ollama_qwen2_5_3b_v0.1","model_version":"0.1.0"}`
  - `POST /predict` → JSON с `request_id`, `model`, `model_version`, `result`
  - Ошибки: пустой ввод → 400 `empty input`; не-протокол → 400 `not_a_protocol`; ошибка провайдера → 502.
- **Docker:** образ `ai-fms-protocol:v0.1`; запуск с `--env-file .env` и `OLLAMA_BASE_URL=http://$(hostname -I | awk '{print $1}'):11434/v1`; smoke-test `/health` и `/predict` проходит.
- **Тесты:** `MODEL_BACKEND=rule_based python -m pytest -v` → **7 passed**.
- **CI:** `.github/workflows/ci.yaml` — pytest + baseline-gate (без API-ключа, rule_based).
- **Smoke-test:** `curl /health` → 200; `curl /version` → ollama model; `curl -X POST /predict` с валидным протоколом → `records`; с пустым вводом → 400.


## 7. Мониторинг, реакция на сбой, rollback

- **Логи эксплуатации:** `artifacts/api_requests.jsonl` — фиксируются `request_id`, `timestamp`, `latency_sec`, `status`, `error`, `model`, `model_version`, `input_chars`. Полный текст и секреты не пишутся.
- **Сигналы качества:** падение `field_accuracy` ниже 0.90 два прогона подряд; рост доли `status=400/502`; рост `latency_sec_avg` более чем в 2 раза.
- **Реакция на сбой:** при ошибке Ollama сервис возвращает контролируемый HTTP 502 (`llm_error`), не traceback.
- **Rollback в Registry:**
  ```python
  from mlflow import MlflowClient
  c = MlflowClient(tracking_uri="sqlite:///mlflow.db")
  c.set_registered_model_alias("protocol_extraction_agent", "production", "1")


## 8. Ресурсы, стоимость, безопасность

- **Ресурсы:** локальная Qwen2.5:3B через Ollama; `latency_sec_avg = 3.2638`; токены 15666 prompt / 1959 completion на 17 кейсов.
- **Стоимость:** 0 ₽ за API (локальный Ollama); затраты — CPU/память/время.
- **Безопасность:**
  - `.env` в `.gitignore`, ключи не коммитятся; `git ls-files` проверен — секретов нет.
  - Ограничение длины входа: `max_length=5000` в Pydantic-модели `PredictRequest`.
  - Тест `test_prompt_injection_no_leak` проходит: попытка инъекции не раскрывает `OLLAMA_API_KEY`/`sk-`.
  - Логи `artifacts/api_requests.jsonl` содержат `request_id`, `latency_sec`, `status`, `error`, `model_version`, `input_chars`; полный текст и ключи не пишутся.На коммите b755a26 файл назывался baseline_extract.py.py; переименование в baseline_extract.py выполнено в 6e94d2d; процедура git checkout и возврат на master отработали корректно.
