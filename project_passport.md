# Паспорт проекта — AI-FMS protocol extraction

## 1. Задача и пользователь
- **Задача:** извлечение структурированных записей из протоколов соревнований по полиатлону.
- **Пользователь:** президент федерации / ответственный секретарь.
- **Вариант:** Б (внешний endpoint DeepSeek, OpenAI-совместимый API).
- **Версия проекта:** 0.1.0.

## 2. Воспроизводимость и lineage
- **Репозиторий:** <ссылка>
- **Commit/Tag:** <git rev-parse HEAD>
- **Python:** 3.12
- **Eval:** `eval/protocol_extraction/v1_0.jsonl`, hash `eval_hash` (см. `artifacts/prepare_report.json`).
- **Модель:** `deepseek-chat`, провайдер DeepSeek, версия `0.1.0`.
- **Промпт:** `prompts/protocol_extraction/v0.1.txt`.

## 3. Метрика и порог
- **Главная метрика:** `field_accuracy`.
- **Порог:** ≥ 0.85 (см. `thresholds.yaml`).
- **Baseline:** rule-based, `field_accuracy` = <значение из artifacts>.
- **Кандидат:** deepseek-chat, `field_accuracy` = <значение>.
- **Два ошибочных случая:** <вставить из artifacts после прогона>.

## 4. MLflow
- **Experiment:** `protocol_extraction`.
- **Run ID baseline:** <из UI>.
- **Run ID candidate:** <из UI>.
- **Registry:** `protocol_extraction_agent`, версия <N>, alias `production`.

## 5. Pipeline и Airflow
- **Шаги:** prepare → evaluate → validate → publish.
- **DAG:** `protocol_extraction_pipeline`.
- **Успешный запуск:** <скриншот/дата>.
- **Заблокированный запуск:** <скриншот/дата, причина>.
- **Повторный запуск:** создаёт новый run, не перезаписывает артефакты.

## 6. API, Docker, тесты, CI
- **Маршруты:** `POST /predict`, `GET /health`, `GET /version`.
- **Docker-образ:** `ai-fms-protocol:v0.1`.
- **Тесты:** `pytest -q`, 4 теста.
- **CI:** GitHub Actions, `.github/workflows/ci.yml`.
- **Smoke-test:** `curl /health` → 200.

## 7. Мониторинг, стоимость, безопасность
- **Логи:** `request_id`, `model_version`, `latency`.
- **Rollback:** вернуть alias `production` на предыдущую версию в Registry; перезапустить сервис.
- **Стоимость:** DeepSeek pay-as-you-go; на 14 кейсах — центы.
- **Безопасность:** ключ только в `.env`, не в коде; пустой ввод → 400; тест на prompt injection — <добавить>.

## 8. Ограничения
- Eval-набор синтетический, 14 кейсов; реальные протоколы могут отличаться.
- LLM-версия зависит от внешнего API; при недоступности — mock-адаптер в тестах.