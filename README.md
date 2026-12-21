# AI-FMS — protocol extraction lifecycle

Учебный проект по жизненному циклу ML/LLM: извлечение данных из протоколов соревнований.

## Быстрый старт (Windows + WSL2 для Airflow)

### 1. Основное окружение
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# впишите DEEPSEEK_API_KEY в .env