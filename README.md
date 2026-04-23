# China Tracker — Система учёта китайских закупок

## Стек
- **Backend:** FastAPI + SQLite (потом PostgreSQL)
- **Frontend:** HTML/JS (Bootstrap)
- **Bot:** python-telegram-bot
- **AI:** OpenAI GPT-4 Vision (парсинг накладных)
- **Port:** 8001

## Структура
```
china_tracker/
├── backend/        ← FastAPI: API, модели, логика
├── frontend/       ← HTML/JS веб-панель
├── bot/            ← Telegram-бот
├── parsers/        ← GPT Vision: распознавание накладных
└── connectors/
    ├── manual.py   ← Ручной ввод (сейчас)
    └── wechat.py   ← WeChatFerry (заглушка, будущее)
```

## Запуск
```bash
cd /opt/openclaw_vps/workspace/china_tracker
pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8001
```

## Конфиг
Все ключи в `/root/key`:
- `CHINA_BOT_TOKEN` — токен Telegram-бота
- `OPENAI_API_KEY` — уже есть
