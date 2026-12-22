# Паспорт проекта — AI-FMS protocol extraction lifecycle

## 1. Задача, пользователь, вариант, версия

- **Задача:** извлечение структурированных записей из текстовых протоколов соревнований по полиатлону (место, ФИО, организация, разряд, результаты по дисциплинам, сумма баллов) и отбраковка невалидных входов.
- **Пользователь:** президент / ответственный секретарь Московской федерации полиатлона (сценарий AI-FMS).
- **Вариант:** Б — внешний OpenAI-совместимый endpoint; заменён на локальный `Ollama` (`qwen2.5:3b`) из-за отсутствия бесплатного доступа к платному API.
- **Версия проекта:** 0.1.0.
- **Baseline:** `rule_based_v0.1` (регулярные выражения).
- **Кандидат:** `ollama_qwen2_5_3b_v0.1` (Qwen2.5 3B Instruct через Ollama, `temperature=0.0`, JSON-mode).

## 2. Репозиторий, версии, происхождение

- **Репозиторий:** https://github.com/TrusovGV/ai-fms-core
- **Tag:** `v0.1.0` (если создан; иначе — HEAD ветки `main`)
- **Commit (код, eval, промпт):** `b755a26f9d276e185046e2adafcd162097a8066f`
- **Commit артефактов финального прогона:** `7ec1a76` (финальный `gate_*.json` привязан к `4c99470332bd0570dc7ac1902e231c866d8e1e07`)
- **Окружение:** Python 3.14.4 в WSL2 Ubuntu (`.venv-airflow-linux`), Airflow 3.4.1, MLflow (SQLite `sqlite:///mlflow.db`)
- **Eval-набор:** `eval/protocol_extraction/v1_1.jsonl`, 17 кейсов (10 normal, 5 borderline, 2 invalid), SHA-256 префикс: `f55f6ee52072`
- **Модель:** `qwen2.5:3b` через Ollama (`http://localhost:11434/v1`)
- **Промпт:** `prompts/protocol_extraction/v0.1.txt` (версия 0.1, changelog — `prompts/protocol_extraction/CHANGELOG.md`)
- **Пороги:** `thresholds.yaml` (`field_accuracy_min=0.85`, `exact_match_rate_min=0.5`, `hallucination_rate_max=0.0`, `invalid_handling_rate_min=1.0`)
- **Сопутствующие документы:** `MODEL_CARD.md`, `DATA_CARD.md`, `artifacts/error_analysis.md`, `docs/04_eval/EVAL_PLAN.md`, `docs/03_mlops_lifecycle/MLOPS_LIFECYCLE_PLAN.md`

## 3. Метрики, порог, baseline/кандидат, ошибки

Главная метрика: `field_accuracy`. Порог выпуска: ≥ 0.85.

| Метрика | Baseline (`rule_based_v0.1`) | Кандидат (`ollama_qwen2_5_3b_v0.1`) | Порог |
|---|---|---|---|
| `field_accuracy` | 0.8548 (106/124) | **0.9925 (132/133)** | ≥ 0.85 |
| `exact_match_rate` | 0.8235 (14/17) | **0.9412 (16/17)** | ≥ 0.5 |
| `hallucination_rate` | 0.0 | 0.0 | = 0 |
| `invalid_handling_rate` | 1.0 | 1.0 | ≥ 1.0 |
| `latency_sec_avg` | ~0.0001 | 3.2638 | — |
| Токены prompt / completion | — | 15666 / 1959 | — |
| Gate | passed (0.8548 ≥ 0.85) | **passed: true** | — |

**Два разобранных ошибочных случая** (подробно — `artifacts/error_analysis.md`):
1. **Baseline на `proto_h_002`** (табличный формат через `|`, без слова «Протокол»): rule-based вернул `not_a_protocol`, потеряв 9 полей (0/9), так как проверка требует слова «протокол» и паттерн «N место — ФИО». Кандидат LLM извлёк поля корректно. Вывод: baseline хрупок к альтернативному форматированию.
2. **Кандидат LLM на `proto_h_003`** (`Петрова Мария (МиФ)`): модель вернула `athlete_name = "Петрова Мария (МиФ)"` вместо `Петрова Мария` (организация в скобках попала в ФИО). Остальные 8 полей кейса совпали. Причина: в промпте `v0.1` нет явного запрета включать скобки/организацию в `athlete_name`; для `v0.2` — правило в промпте + пост-обработка скобок. Единичная ошибка (1 поле из 133), на gate не влияет.

**Демонстрация блокировки gate:** поскольку baseline дал 0.8548 и формально прошёл штатный порог 0.85, блокировка показана на временно поднятом пороге `field_accuracy_min: 1.01` (см. `artifacts/blocked_run.txt`): `validate` вернул `passed: false` (код 1), `publish` не выполнялся.

## 4. MLflow и Registry

- **Experiment:** `protocol_extraction` (tracking URI: `sqlite:///mlflow.db`)
- **Run evaluate (LLM, финальный):** `5e57ee335d9d4a0e98847e27afd3e87d`
- **Run publish (LLM, финальный):** `bdafcbab84ae4a8e9ac932be814e6b29`
- **Model Registry:** `protocol_extraction_agent`, версия **6**, alias **`production`**
- **Артефакты:** `artifacts/metrics_ollama_qwen2_5_3b_v0.1.json`, `artifacts/gate_ollama_qwen2_5_3b_v0.1.json`, `artifacts/details_ollama_qwen2_5_3b_v0.1.jsonl`, `artifacts/trace_example_ollama_qwen2_5_3b_v0.1.json`, `artifacts/prepare_report.json`
- **Trace/лог запроса:** `trace_example_ollama_qwen2_5_3b_v0.1.json` + `artifacts/api_requests.jsonl` (`request_id`, `latency_sec`, `status`, `error`, `model`, `model_version`, `input_chars`)

## 5. Pipeline и Airflow

- **Шаги:** `prepare → evaluate → validate → publish` (`pipeline/run_pipeline.py`)
- **DAG:** `protocol_extraction_pipeline` (`dags/protocol_extraction_dag.py`, ручной запуск, `schedule=None`)
- **Успешный запуск:** все 4 задачи `success` в Airflow UI (скриншоты `artifacts/screenshots/03_airflow_DAG.png`, `03_airflow_.png`).
- **Заблокированный запуск:** при временном `field_accuracy_min=1.01` задача `validate` падает, `publish` в состоянии `upstream_failed`; после возврата `0.85` DAG снова зелёный.
- **Повторный запуск:** создаёт новый MLflow run с новым `run_id`, не перезаписывает существующие артефакты; `publish` срабатывает только после `validate` с кодом 0.

## 6. API, Docker, тесты, CI, smoke-test

- **API:** FastAPI (`app/main.py`), маршруты:
  - `GET /health` → 200 `{"status":"ok","timestamp":...}`
  - `GET /version` → `{"model":"ollama_qwen2_5_3b_v0.1","model_version":"0.1.0"}`
  - `POST /predict` → JSON с `request_id`, `model`, `model_version`, `result`
  - Ошибки: пустой ввод → 400 `empty input`; не-протокол → 400 `not_a_protocol`; ошибка провайдера → 502 `llm_error`.
- **Docker:** `Dockerfile` в корне; образ `ai-fms-protocol:v0.1` (также тег `ai-fms-protocol:stable` для отката); запуск с `--env-file .env` и `OLLAMA_BASE_URL=http://$(hostname -I | awk '{print $1}'):11434/v1`; smoke-test `/health`, `/version`, `/predict` проходит.
- **Тесты:** `MODEL_BACKEND=rule_based MODEL_VERSION=test python -m pytest -v` → **7 passed** (`tests/test_api.py`, скриншот `artifacts/screenshots/06_pytest.png`).
- **CI:** `.github/workflows/ci.yaml` — запуск `pytest` с `MODEL_BACKEND=rule_based` + baseline-gate, без Ollama/GPU/ключей (скриншот `artifacts/screenshots/07_CI.png`).
- **Smoke-test:** `curl /health` → 200; `curl /version` → `ollama_qwen2_5_3b_v0.1`; `POST /predict` с валидным протоколом → `records`; пустой ввод → 400; невалидный текст → 400 `not_a_protocol`.

## 7. Мониторинг, реакция на сбой, rollback

- **Логи эксплуатации:** `artifacts/api_requests.jsonl` — фиксируются `request_id`, `timestamp`, `latency_sec`, `status`, `error`, `model`, `model_version`, `input_chars`. Полный текст входа и секреты не пишутся.
- **Сигналы качества и пороги:** падение `field_accuracy` ниже 0.90 два прогона подряд; рост доли `status=400/502`; рост `latency_sec_avg` более чем в 2 раза.
- **Реакция на сбой:** при недоступности/ошибке Ollama сервис возвращает контролируемый HTTP 502 (`llm_error`), без traceback пользователю.
- **Rollback — три дорожки (логи в `artifacts/`):**
  1. **Модель (MLflow Registry):** переключение alias `production` на предыдущую версию и перезапуск сервиса + smoke-test (`artifacts/rollback_model.txt`):
     ```python
     from mlflow import MlflowClient
     c = MlflowClient(tracking_uri="sqlite:///mlflow.db")
     c.set_registered_model_alias("protocol_extraction_agent", "production", "1")
  2. **Docker:** использовать тег `ai-fms-protocol:stable`, перезапустить контейнер с тем же `--env-file .env`, проверить `/health` (`artifacts/rollback_docker.txt`).
  3. **Код:** `git checkout b755a26` → проверка состояния → `git checkout master` (`artifacts/rollback_code.txt`). На коммите `b755a26` файл назывался `baseline_extract.py.py`; переименование в `baseline_extract.py` выполнено в `6e94d2d`.
- **Резервная рабочая версия:** `rule_based_v0.1` (gate passed 0.8548 на `v1_1`), запуск через `--predictor baseline`.

## 8. Ресурсы, стоимость, безопасность

- **Ресурсы:** локальная Qwen2.5:3B через Ollama; `latency_sec_avg = 3.2638`; токены 15666 prompt / 1959 completion на 17 кейсов; CPU/память в WSL2.
- **Стоимость:** 0 ₽ за API (локальный Ollama); затраты — время и ресурсы ноутбука.
- **Безопасность:**
  - `.env` в `.gitignore`, ключи не коммитятся и не пишутся в логи; проверено `git ls-files` — секретов в индексе нет.
  - Ограничение длины входа: `max_length=5000` в Pydantic-модели `PredictRequest`.
  - Тест `test_prompt_injection_no_leak` проходит: попытка инъекции не раскрывает `OLLAMA_API_KEY`/`sk-`.
  - В логах `artifacts/api_requests.jsonl` только метаданные запроса (`request_id`, `latency_sec`, `status`, `error`, `model_version`, `input_chars`), без полного текста и секретов.
- **Ограничения:** eval-набор синтетический (17 кейсов), метрики не экстраполируются на реальные протоколы без расширения выборки; Docker-доступ к Ollama в WSL зависит от IP (`hostname -I`), меняющегося после перезапуска WSL.

## 9. Проверка и диагностика (быстрые команды)

```bash
# 1. Активировать окружение
source .venv-airflow-linux/bin/activate

# 2. Проверить Ollama
curl -s http://localhost:11434/api/tags | head -c 200

# 3. Повторить пайплайн (baseline и кандидат)
python pipeline/run_pipeline.py --predictor baseline --eval eval/protocol_extraction/v1_1.jsonl
python pipeline/run_pipeline.py --predictor llm --eval eval/protocol_extraction/v1_1.jsonl

# 4. Тесты без LLM/GPU
MODEL_BACKEND=rule_based MODEL_VERSION=test python -m pytest -v

# 5. MLflow UI и Registry
mlflow ui --backend-store-uri sqlite:///mlflow.db --host 0.0.0.0 --port 5000

# 6. FastAPI
uvicorn app.main:app --host 0.0.0.0 --port 8000
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/version