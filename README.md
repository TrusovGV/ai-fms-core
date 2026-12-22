# AI-FMS — жизненный цикл LLM-агента для извлечения протоколов соревнований

Учебный проект по курсу **«Жизненный цикл ML и LLM моделей»**: небольшой LLM-агент проходит полный цикл — от постановки задачи и eval-набора до FastAPI, Docker, Airflow, MLflow Registry, quality gate и отката.

**Домен:** Московская федерация полиатлона (сценарий AI-FMS).  
**Задача:** извлечение структурированных записей из текстовых протоколов соревнований (место, ФИО, организация, разряд, результаты, сумма) и отбраковка невалидных входов.  
**Пользователь:** президент / ответственный секретарь федерации.

---

## Архитектура

```mermaid
flowchart LR
    E["eval v1_1.jsonl"] --> P["prepare"]
    P --> EV["evaluate: baseline / LLM"]
    EV --> V{"validate: quality gate"}
    V -->|PASS| PUB["publish: MLflow Registry"]
    V -->|FAIL| BLK["blocked"]
    PUB --> API["FastAPI + Docker"]
    API --> LOG["api_requests.jsonl"]
    OLLAMA["Ollama qwen2.5:3b"] --> EV
    OLLAMA --> API
    AF["Airflow DAG protocol_extraction_pipeline"] --> P
```

- **Baseline:** `rule_based_v0.1` (регулярные выражения).
- **Кандидат:** `ollama_qwen2_5_3b_v0.1` — Qwen2.5 3B Instruct через локальный Ollama (temperature=0.0, JSON-mode).
- **Пайплайн:** prepare → evaluate → validate → publish, запускается вручную и через Airflow DAG.
- **Трекинг:** MLflow (SQLite) + Model Registry `protocol_extraction_agent`.
- **Сервис:** FastAPI (`/health`, `/version`, `/predict`) в Docker.
- **Мониторинг:** структурированный лог `artifacts/api_requests.jsonl` (request_id, latency_sec, status, model_version, input_chars).

## Результаты оценки

Eval v1_1: 17 кейсов (10 normal / 5 borderline / 2 invalid).

| Метрика | Baseline `rule_based_v0.1` | Кандидат `ollama_qwen2_5_3b_v0.1` | Порог gate |
|---|---|---|---|
| field_accuracy | 0.8548 (106/124) | **0.9925** (132/133) | ≥ 0.85 |
| exact_match_rate | 0.8235 (14/17) | **0.9412** (16/17) | ≥ 0.5 |
| hallucination_rate | 0.0 | 0.0 | = 0 |
| invalid_handling_rate | 1.0 | 1.0 | ≥ 1.0 |
| latency_sec_avg | ~0.0001 | 3.2638 | — |
| Токены prompt / completion | — | 15666 / 1959 | — |
| Gate | passed | passed | — |

MLflow: experiment `protocol_extraction`, финальный run evaluate `5e57ee335d9d4a0e98847e27afd3e87d`, publish `bdafcbab84ae4a8e9ac932be814e6b29`; Registry `protocol_extraction_agent`, версия 6, alias `production`.

Baseline на v1_1 дал 0.8548 и формально прошёл штатный порог 0.85. Блокировка quality gate продемонстрирована двумя экспериментами с временно завышенным порогом в `thresholds.yaml`:

1. `field_accuracy_min: 1.01` — текстовый лог: `artifacts/blocked_run.txt`;
2. `field_accuracy_min: 0.995` — запуск через Airflow, задача `validate` упала, `publish` заблокирован: скриншот `03_airflow_blocked.png`.

## Быстрый старт (WSL2 Ubuntu)

### 1. Окружение

```bash
python3.12 -m venv .venv-airflow-linux
source .venv-airflow-linux/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 2. Ollama и модель

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b
ollama serve
```

### 3. Baseline и кандидат

```bash
python pipeline/run_pipeline.py --predictor baseline --eval eval/protocol_extraction/v1_1.jsonl
python pipeline/run_pipeline.py --predictor llm --eval eval/protocol_extraction/v1_1.jsonl
```

### 4. MLflow UI

```bash
mlflow ui --backend-store-uri sqlite:///mlflow.db --host 0.0.0.0 --port 5000
```

Открыть: <http://localhost:5000>.

### 5. FastAPI

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/version
curl -X POST http://127.0.0.1:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"text":"Протокол. Четырёхборье. Женщины. 1 место — Иванова Анна, МГУ, КМС, плавание 100 м: 1:22.8, бег 60 м: 8.3, бег 1000 м: 3:16.2, стрельба: 86, сумма 310."}'
```

### 6. Docker

```bash
docker build -t ai-fms-protocol:v0.1 .
docker run -d -p 8000:8000 --env-file .env \
  -v "$(pwd)/artifacts:/app/artifacts" \
  -e OLLAMA_BASE_URL=http://$(hostname -I | awk '{print $1}'):11434/v1 \
  -e OLLAMA_MODEL=qwen2.5:3b -e MODEL_BACKEND=llm \
  --name ai-fms-api ai-fms-protocol:v0.1
curl -s http://127.0.0.1:8000/version; echo
```

> IP WSL меняется после перезапуска. Для нативного запуска FastAPI в WSL достаточно `OLLAMA_BASE_URL=http://localhost:11434/v1`.

### 7. Тесты (без API и GPU)

```bash
MODEL_BACKEND=rule_based MODEL_VERSION=test python -m pytest -v
# 7 passed
```

### 8. Airflow (WSL2, отдельный venv)

```bash
source ~/.venvs/airflow-linux/bin/activate
export AIRFLOW_HOME="$HOME/airflow"
export AIRFLOW__CORE__DAGS_FOLDER="/mnt/g/Герман/Докторская ДПН/Репозиторий/ai-fms-core/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
airflow standalone
```

Открыть <http://localhost:8080> и запустить DAG `protocol_extraction_pipeline` вручную.

## Откат

Три дорожки, все продемонстрированы в `artifacts/`:

- **Модель (MLflow Registry):** переключить alias `production` на предыдущую версию и перезапустить сервис — `artifacts/rollback_model.txt`.
- **Docker:** тег `ai-fms-protocol:stable`, перезапуск контейнера с тем же `--env-file .env` — `artifacts/rollback_docker.txt`.
- **Код:** `git checkout b755a26` → возврат на master — `artifacts/rollback_code.txt`.

Резервная рабочая версия при проблемах с LLM — `rule_based_v0.1`, запуск через `--predictor baseline`.

## Скриншоты

| Скриншот | Что показывает |
|---|---|
| ![MLflow runs](artifacts/screenshots/01_mlflow_runs.png) | Прогоны evaluate/publish в MLflow |
| ![MLflow Registry](artifacts/screenshots/02_mlflow_registry.png) | Registry: версии модели и alias `production` |
| ![Airflow DAG](artifacts/screenshots/03_airflow_DAG.png) | Граф DAG `protocol_extraction_pipeline` |
| ![Airflow blocked](artifacts/screenshots/03_airflow_blocked.png) | Заблокированный запуск: задача `validate` упала на завышенном пороге |
| ![FastAPI predict](artifacts/screenshots/04_FastAPI_predict_1.png) | Ответ `/predict` |
| ![pytest](artifacts/screenshots/06_pytest.png) | Прогон тестов |
| ![CI](artifacts/screenshots/07_CI.png) | CI-пайплайн |

## Структура репозитория

```text
app/           FastAPI + адаптер модели
pipeline/      prepare, evaluate, validate, publish, predictors
dags/          Airflow DAG
eval/          v1_1.jsonl (17 кейсов)
prompts/       v0.1.txt + CHANGELOG.md
artifacts/     метрики, gate, предсказания, trace, rollback-логи, screenshots
tests/         pytest (7 тестов)
docs/          MLOPS_LIFECYCLE_PLAN.md, EVAL_PLAN.md
project_passport.md, MODEL_CARD.md, DATA_CARD.md
Dockerfile, .env.example, thresholds.yaml, .github/workflows/ci.yaml
```

## Документация

- `project_passport.md` — паспорт проекта, run ID, gate, rollback.
- `MODEL_CARD.md` — карточка модели-кандидата и baseline.
- `DATA_CARD.md` — карточка eval-набора v1_1.
- `docs/04_eval/EVAL_PLAN.md` — рубрика и методология оценки.
- `docs/03_mlops_lifecycle/MLOPS_LIFECYCLE_PLAN.md` — жизненный цикл.

## Ограничения

- Eval-набор синтетический (17 кейсов); метрики не экстраполируются на реальные протоколы без расширения выборки.
- Локальная Qwen2.5 3B: латентность ~3.26 с/кейс; возможны ошибки на нестандартных форматах (пример — `proto_h_003`).
- LLM-путь требует запущенного Ollama; без него сервис/тесты работают через `MODEL_BACKEND=rule_based`.
- Docker-доступ к Ollama в WSL зависит от IP (`hostname -I`), который меняется после перезапуска.

## Безопасность

- `.env` в `.gitignore`, ключи не коммитятся и не пишутся в логи.
- Вход ограничен `max_length=5000`.
- Тест `test_prompt_injection_no_leak` проверяет отсутствие утечки ключей при инъекции.
- В `api_requests.jsonl` пишутся только метаданные запроса, без полного текста и секретов.
