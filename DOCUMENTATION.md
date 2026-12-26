# Threads API Platform — Документация

## Архитектура

**Стек:** FastAPI (Python 3.12) + SQLAlchemy + PostgreSQL + Redis → SPA frontend (vanilla JS, CSS)

```
┌──────────┐    ┌───────────────┐    ┌────────────┐
│  Браузер  │───▶│  FastAPI App  │───▶│ PostgreSQL │
│  (SPA)    │    │  (uvicorn)    │    └────────────┘
└──────────┘    │               │    ┌────────────┐
                │  Services:    │───▶│  Redis     │
                │  -Auth        │    └────────────┘
                │  -Content Gen │    ┌────────────────┐
                │  -Image Gen   │───▶│  Gemini API    │
                │  -Threads API │    └────────────────┘
                │  -Ads Manager │    ┌────────────────┐
                │  -Token Mgr   │───▶│  Meta API      │
                │  -Scheduler   │    └────────────────┘
                │  -Telegram Bot│    ┌────────────────┐
                └──────────────┘    │  Threads API   │
                                    └────────────────┘
```

**Инфраструктура:** Deploy на Railway через Dockerfile, 1 сервис (threads-copilot). PostgreSQL — отдельный плагин Railway. 5GB volume для изображений.

---

## 1. Фронтенд (SPA)

### Структура

| Файл | Назначение |
|------|-----------|
| `index.html` | SPA корень — login screen + app-root + модалки |
| `css/style.css` | Тёмная тема, сетки, таблицы, формы, адаптив |
| `js/utils.js` | Общие хелперы: `debounce`, `escapeHtml` (обязателен для чужого текста в `innerHTML`) |
| `js/api.js` | HTTP-клиент с Bearer-авторизацией, токен в sessionStorage |
| `js/app.js` | Роутинг по hash (hashchange), инициализация |
| `js/dashboard.js` | 📊 Dashboard — сводка метрик, последние посты |
| `js/posts.js` | 📝 Posts — генерация, модерация, публикация |
| `js/analytics.js` | 📈 Analytics — графики, метрики, синк из Threads |
| `js/leads.js` | 👥 Leads — список, фильтры, статусы, экспорт CSV |
| `js/ads.js` | 📢 Ads — создание кампаний, авто-оптимизация |
| `js/reports.js` | 📄 Reports — генерация и отправка отчётов |

### Разделы

#### Login
- GET `/auth/login` → получает `API_BEARER_TOKEN`, сохраняет в sessionStorage
- Все последующие запросы с заголовком `Authorization: Bearer <token>`

#### Dashboard
- 4 карточки: Published Posts, Pending Review, Views (7d), Total Leads
- Список последних pending и published постов

#### Posts
- **Generate AI Posts** — ввод количества (1–25), кнопка → POST `/posts/generate`
- **Pending Review** — таблица, Approve / Reject
- **Approved** — Publish / Reject
- **Published** — список опубликованных с Threads ID
- **Модальное окно** — просмотр/редактирование текста и image_prompt, сохранение, генерация изображения

#### Analytics
- Метрики: Published, Views 7d, Replies 7d, Pending
- Chart.js бар-график просмотров
- Таблица метрик по постам (Views, Likes, Replies, Reposts, Quotes, Clicks)
- Кнопка Sync — POST `/analytics/sync`

#### Leads
- Таблица лидов со статусами (New, Contacted, Qualified, Converted, Lost)
- Фильтр по статусу
- Изменение статуса через select
- Экспорт CSV

#### Ads
- Создание кампании (Name, Objective, Daily Budget)
- Таблица кампаний с метриками (Impressions, Clicks, Spend, ROAS)
- Pause/Activate
- Auto-Optimize (автоматическая оптимизация)
- Просмотр Insights по кампании

#### Reports
- Генерация отчёта (JSON / HTML)
- Отправка в Telegram

---

## 2. API Endpoints (FastAPI)

### Auth

| Метод | Path | Описание |
|-------|------|----------|
| POST | `/auth/login` | Вход по паролю, возвращает Bearer token |

### Posts

| Метод | Path | Описание |
|-------|------|----------|
| POST | `/posts/generate` | Генерация пачки постов (Gemini + Imagen) |
| POST | `/posts/{id}/generate-image` | Генерация изображения для конкретного поста |
| POST | `/posts/publish` | Создание контейнера и публикация в Threads |
| POST | `/posts/schedule` | Создание поста со статусом pending |
| GET | `/posts/pending` | Список pending постов |
| GET | `/posts/` | Список постов (фильтр по status) |
| GET | `/posts/{id}` | Детали поста |
| PATCH | `/posts/{id}` | Обновление текста/image_prompt |
| PATCH | `/posts/{id}/approve` | Одобрить пост |
| PATCH | `/posts/{id}/reject` | Отклонить пост |
| POST | `/posts/{id}/publish` | Опубликовать существующий пост |

### Analytics

| Метод | Path | Описание |
|-------|------|----------|
| POST | `/analytics/sync` | Синхронизировать метрики из Threads API |
| GET | `/analytics/posts?days=N` | Агрегированные метрики за N дней |
| GET | `/analytics/top?metric=X&limit=N` | Топ постов по метрике |
| GET | `/analytics/ads?days=N` | Аналитика рекламных кампаний |
| GET | `/analytics/summary` | Сводка для Dashboard |

### Leads

| Метод | Path | Описание |
|-------|------|----------|
| GET | `/leads/` | Список лидов |
| PATCH | `/leads/{id}/status` | Изменить статус лида |
| GET | `/leads/export.csv` | Экспорт лидов в CSV |

### Ads

| Метод | Path | Описание |
|-------|------|----------|
| POST | `/ads/campaigns` | Создать кампанию в Meta Marketing API |
| GET | `/ads/campaigns` | Список кампаний |
| GET | `/ads/campaigns/{id}` | Детали кампании |
| PATCH | `/ads/campaigns/{id}/status` | Pause/Activate кампанию |
| GET | `/ads/campaigns/{id}/insights` | Метрики кампании |
| POST | `/ads/optimize` | Авто-оптимизация кампаний |

### Webhooks

| Метод | Path | Описание |
|-------|------|----------|
| POST | `/webhooks/threads` | Webhook от Threads (логи событий) |

### Reports

| Метод | Path | Описание |
|-------|------|----------|
| GET | `/reports/weekly` | Генерация отчёта за период |
| POST | `/reports/generate-and-send` | Сгенерировать и отправить в Telegram |

### Health

| Метод | Path | Описание |
|-------|------|----------|
| GET | `/health` | Healthcheck |

---

## 3. Контент-генерация (Gemini + Imagen)

### Text Generation (`services/content_gen.py`)

- **Модель:** `gemini-2.5-flash` через `google.genai.Client`
- **Промпт:** Системный промпт для Shopify/e-commerce ниши (миграция Wix/Squarespace/WordPress → Shopify)
- **Формат ответа:** JSON-массив `[{title, text, image_prompt}]`
- **Параметры:** temperature=0.9, top_p=0.95
- **Пачки:** до 25 постов за раз

### Image Generation (`services/image_gen.py`)

- **Модель:** `imagen-4.0-generate-001` (тот же API-ключ Gemini)
- **Формат:** 1:1 квадратное изображение
- **Сохранение:** `/frontend/images/{post_id}.png` (persistent Railway volume)
- **URL:** полный публичный URL через `RAILWAY_PUBLIC_DOMAIN` (для Threads API)
- **post_type:** автоматически меняется на `IMAGE` при успешной генерации

### Пайплайн генерации

```
POST /posts/generate {count: N}
  → Gemini генерирует N постов (текст + image_prompt)
  → Сохранение в БД (status: pending)
  → Imagen генерирует изображение для каждого поста
  → Обновление image_url + post_type = IMAGE
  → Возврат списка созданных постов
```

---

## 4. Публикация в Threads

### Процесс (`services/threads_client.py`)

```
POST /posts/{id}/publish
  → Проверка статуса (approved/pending)
  → Создание контейнера (TEXT / IMAGE / VIDEO / CAROUSEL)
  → Публикация контейнера через Threads Graph API
  → Запись threads_post_id, даты публикации
  → Статус → published
```

### Media types

| Тип | Эндпоинт | Что передаётся |
|-----|---------|----------------|
| TEXT | `{user_id}/threads` | `media_type=TEXT, text=...` |
| IMAGE | `{user_id}/threads` | `media_type=IMAGE, image_url=..., text=...` |
| VIDEO | `{user_id}/threads` | `media_type=VIDEO, video_url=..., text=...` |
| CAROUSEL | `{user_id}/threads` | `media_type=CAROUSEL, children=id1,id2,...` |

### Token lifecycle (`services/token_manager.py`)

- Хранение: таблица `tokens`
- Short-lived → Long-lived (60 дней)
- Авто-обновление за 7 дней до истечения
- Fallback на `THREADS_ACCESS_TOKEN` из env

---

## 5. Модели БД

### Post (`models/post.py`)

| Поле | Тип | Описание |
|------|-----|----------|
| id | Integer PK | Автоинкремент |
| title | String(255) | Заголовок |
| text | Text | Текст поста (≤500 символов) |
| image_url | String(512) | URL сгенерированного изображения |
| image_prompt | Text | Промпт для Imagen |
| post_type | Enum(TEXT/IMAGE/VIDEO/CAROUSEL) | Тип контента |
| status | Enum(pending/approved/published/rejected/failed) | Статус модерации |
| scheduled_at | DateTime | Запланированная дата |
| published_at | DateTime | Фактическая публикация |
| threads_post_id | String(255) | ID в Threads |

### AdCampaign (`models/ad_campaign.py`)

| Поле | Описание |
|------|----------|
| id, name, objective | Основные |
| status | draft/active/paused/archived |
| budget_daily, budget_lifetime | Бюджеты |
| meta_campaign_id, meta_ad_set_id, meta_ad_id | ID в Meta |
| impressions, clicks, spend, leads_count | Метрики |
| cpa, roas, roas_target, max_cpa | Оптимизация |
| is_ab_test | A/B тест |

### Lead (`models/lead.py`)

| Поле | Описание |
|------|----------|
| source | threads/telegram/manual/webhook |
| threads_user_id, username | Данные пользователя |
| trigger_text | Текст-триггер |
| status | new/contacted/qualified/converted/lost |

### PostMetric (`models/post_metric.py`)

| Поле | Описание |
|------|----------|
| post_id | FK → posts |
| date | Дата сбора |
| views, likes, replies, reposts | Метрики |
| quotes, reach, clicks | Доп. метрики |

### Token (`models/token.py`)

| Поле | Описание |
|------|----------|
| user_id | Идентификатор пользователя |
| threads_access_token | Access token |
| expires_at, refresh_at | Даты истечения |
| scopes | Права доступа |

### WebhookEvent (`models/webhook_event.py`)

| Поле | Описание |
|------|----------|
| source, event_type | Источник и тип события |
| raw_payload | JSON-сырые данные |

---

## 6. Переменные окружения

| Переменная | По умолчанию | Описание |
|------------|-------------|----------|
| `DATABASE_URL` | `postgresql://...` | Подключение к БД |
| `REDIS_URL` | `redis://...` | Подключение к Redis |
| `GEMINI_API_KEY` | — | Ключ Google AI (Gemini + Imagen) |
| `IMAGEN_MODEL` | `imagen-4.0-generate-001` | Модель Imagen |
| `THREADS_APP_ID` | `1309503364678769` | App ID Threads |
| `THREADS_APP_SECRET` | — | App Secret |
| `THREADS_ACCESS_TOKEN` | — | Long-lived токен |
| `THREADS_USER_ID` | — | ID пользователя Threads |
| `META_ACCESS_TOKEN` | — | Токен Meta Marketing API |
| `META_AD_ACCOUNT_ID` | — | ID рекламного кабинета |
| `API_BEARER_TOKEN` | `change-me` | Пароль для входа в админку |
| `TELEGRAM_BOT_TOKEN` | — | Токен Telegram бота |
| `TELEGRAM_CHAT_ID` | — | Чат для уведомлений |
| `REDIRECT_URI` | `https://localhost/callback` | Redirect URI OAuth |
| `IMAGEN_MODEL` | `imagen-4.0-generate-001` | Модель генерации картинок |
| `RAILWAY_PUBLIC_DOMAIN` | (авто) | Домен для публичных URL |

---

## 7. Безопасность

- **Аутентификация:** Bearer token в заголовке `Authorization`
- **Вход:** POST `/auth/login` с паролем (env `API_BEARER_TOKEN`)
- **Rate limiting:** slowapi — 200 запросов/минуту
- **Auth middleware:** `optional_auth_middleware` — проверяет Bearer на всех маршрутах, кроме `/health`, SPA и логина
- **CORS:** разрешены все origin
- **5xx alert:** при ошибках сервера → уведомление в Telegram

---

## 8. Инфраструктура (Railway)

### Dockerfile (корневой `Dockerfile`)
```
FROM python:3.12-slim
→ Копирует threads_platform + frontend
→ pip install dependencies
→ ENTRYPOINT: gunicorn / uvicorn
```

### railway.json
```json
{
  "build": { "builder": "DOCKERFILE" },
  "deploy": {
    "volumes": [{ "mountPath": "/frontend/images", "size": "5GB" }]
  }
}
```

### База данных
- Плагин Railway PostgreSQL
- Alembic для миграций (`threads_platform/migrations/`)

---

## 9. Telegram Bot

Файл: `bot/telegram_bot.py`

- Уведомления о 5xx ошибках
- Отправка сгенерированных отчётов
- Настраивается через `TELEGRAM_BOT_TOKEN` и `TELEGRAM_CHAT_ID`

---

## 10. Разработка (локально)

### Весь стек в Docker

```bash
docker compose up -d --build   # http://localhost
```

- Нужен `threads_platform/.env`. `API_BEARER_TOKEN` должен отличаться от `change-me`, иначе вход отвечает 503.
- Новый префикс роутера в `threads_platform/api/` нужно добавить и в `nginx-frontend.conf` (это проверяет тест).

### Тесты

```bash
cd threads_platform && python -m unittest discover -s tests -t .
```

Postgres и сеть не нужны.

### Без Docker для API

```bash
# Запустить БД и Redis
docker compose up -d postgres redis

# Установить зависимости
cd threads_platform && pip install -r requirements.txt

# Запустить API
uvicorn main:app --reload --port 8080

# Открыть фронтенд
open frontend/index.html
```

Переменные окружения в `threads_platform/.env`:
```
GEMINI_API_KEY=...
THREADS_ACCESS_TOKEN=...
THREADS_USER_ID=...
API_BEARER_TOKEN=...