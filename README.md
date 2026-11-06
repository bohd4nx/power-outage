# Ukraine Power Outage API

Публічний API графіків погодинних відключень електроенергії для областей України в єдиному форматі.

## Запуск

Потрібен Docker та Docker Compose.

```bash
cp .env.example .env
docker compose up --build
```

Перевірка стану:

```bash
curl http://127.0.0.1:8000/health
```
