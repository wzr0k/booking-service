# Booking Service

> Сервис онлайн-записи на приём для мастеров (парикмахеры, репетиторы, врачи): рабочие часы, слоты, брони, напоминания в Telegram.

[Демо](#) · [Swagger](http://localhost:8000/docs) · [Issues](#)

## Проблема

Мастеру нужно принимать записи, не тратя время на переписку, и не допускать накладок. Клиенту нужен понятный список свободных слотов и подтверждение записи.

## Возможности

- Мастер задаёт рабочие часы и длительность приёма на каждый день недели.
- Автоматическая генерация слотов на дату.
- Бронирование слота с защитой от двойного бронирования.
- Отмена брони и освобождение слота.
- Уведомления в Telegram: мастеру о новой брони, клиенту и мастеру — за час до приёма.
- Фоновый планировщик напоминаний на `asyncio.Task`.

## Стек

- Python 3.12, FastAPI, Uvicorn
- SQLAlchemy 2.x (async), asyncpg, Alembic
- PostgreSQL 16
- Pydantic v2 + pydantic-settings
- aiogram 3.x
- pytest, pytest-asyncio, httpx
- ruff, mypy
- Docker, docker-compose, GitHub Actions

## Быстрый запуск

```bash
git clone <repo-url> booking-service
cd booking-service
cp .env.example .env
docker compose up --build
```

Откройте Swagger: <http://localhost:8000/docs>

## API

| Метод  | Путь                                         | Описание                                  |
|--------|----------------------------------------------|-------------------------------------------|
| POST   | `/api/v1/masters`                            | Создать мастера                           |
| GET    | `/api/v1/masters/{id}`                       | Получить мастера с рабочими часами        |
| POST   | `/api/v1/masters/{id}/hours`                 | Задать рабочие часы                       |
| GET    | `/api/v1/masters/{id}/slots?date=YYYY-MM-DD` | Свободные слоты на дату                    |
| POST   | `/api/v1/bookings`                           | Создать бронь (201 / 409)                 |
| DELETE | `/api/v1/bookings/{id}`                      | Отменить бронь                            |
| GET    | `/api/v1/masters/{id}/bookings?date=...`     | Активные брони на дату                    |
| GET    | `/health`                                    | Проверка живости → `{"status": "ok"}`     |

## Защита от двойного бронирования

- **БД:** частичный уникальный индекс
  `CREATE UNIQUE INDEX uq_active_booking ON bookings (master_id, start_at) WHERE status = 'active'`.
- **Транзакция:** вставка брони выполняется в транзакции; при гонке срабатывает `IntegrityError`.
- **Код:** предварительная проверка существующей активной брони `+` обработка `IntegrityError` → `409 Conflict`.

Отменённая бронь (`status='cancelled'`) не попадает под индекс, поэтому слот снова доступен.

## Тесты

```bash
pytest --cov=app
```

## Архитектура

```
app/
  main.py        # FastAPI app, роутеры, планировщик напоминаний
  config.py      # Settings (pydantic-settings)
  db.py          # engine, session, Base
  models.py      # SQLAlchemy-модели
  schemas.py     # Pydantic-схемы
  slots.py       # генерация слотов
  notify.py      # Telegram-уведомления
  security.py    # проверка мастера
  api/
    masters.py
    slots.py
    bookings.py
alembic/         # миграции
tests/           # pytest
```

## Roadmap

- [x] генерация слотов
- [x] защита от конфликтов
- [x] Telegram-уведомления
- [ ] отмена и перенос
- [ ] оплата

## Лицензия

MIT
