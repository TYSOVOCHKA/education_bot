# edu-bot

Telegram-бот для учеников школы: тест уровня, ежедневные вопросы по Python и C#,
интервальное повторение, баллы и обмен баллов на услуги преподавателя.

Правила и схема — в [docs/SPEC.md](docs/SPEC.md). Спорные места и принятые
решения — в [docs/DECISIONS.md](docs/DECISIONS.md).

## Стек

Python 3.11, aiogram 3, PostgreSQL 17, SQLAlchemy 2 (async), Alembic, Redis 7,
Docker Compose, uv.

## Быстрый старт

```bash
# 1. Зависимости
uv sync

# 2. Секреты: BOT_TOKEN от @BotFather, OWNER_ID — свой Telegram ID
cp .env.example .env        # на Windows: copy .env.example .env

# 3. База и Redis (локально — с публикацией портов)
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d db redis

# 4. Схема
uv run alembic upgrade head

# 5. Банк вопросов (40 Python + 30 C# из tgbot/data/questions)
uv run python -m tgbot.tools.import_questions

# 6. Бот
uv run python -m tgbot
```

На Windows порт Postgres на хосте — `55432` (в `.env` уже так), потому что
локальный `5432` бывает занят. Внутри Docker бот ходит на `db:5432`, это
прописано в `docker-compose.yml`. Публикация портов живёт только в
`docker-compose.dev.yml`; на сервере она не нужна и не подключается.

Прокси `PROXY_URL` нужен только дома; на сервере оставить пустым.

### Если Telegram не открывается

`PROXY_URL` понимает `http://127.0.0.1:1443`, `socks5://127.0.0.1:1080` и
просто `127.0.0.1:1443` — без схемы подставляется `http://`.

MTProto-прокси для клиента Telegram (TgWsProxy и подобные) боту не подходит:
это другой протокол, Bot API работает по HTTPS. Нужен VPN или HTTP/SOCKS
прокси.

Проверить связь, не запуская бота:

```bash
uv run python scripts/check_telegram.py
```

Скрипт пробует настроенный прокси, `http://` и `socks5://` и показывает, что
именно не работает. Сам бот при старте тоже проверяет связь и пишет
человеческое сообщение вместо трейсбека.

## Первый запуск

1. Владелец создаётся автоматически из `OWNER_ID` при старте бота.
2. `/admin` → «Приглашения» → «Новый ученик»: бот выдаёт ссылку
   `https://t.me/<bot>?start=<код>`, она живёт 7 дней.
3. Ученик переходит по ссылке, выбирает язык и проходит тест уровня.
4. `/admin` → «Услуги»: добавить услугу и цену в баллах.

## Как это устроено

| Слой | Где | Что делает |
|---|---|---|
| Транспорт | `tgbot/handlers/` | принимает обновления и показывает экраны |
| Правила продукта | `tgbot/services/` | доступ, выдача вопросов, ответ, баллы, заявки |
| Запросы | `tgbot/repositories/` | SQL через SQLAlchemy |
| Чистые функции | `tgbot/rules/` | день по Москве, стрик, повторения, уровень, тест |
| Модель | `tgbot/db/models.py`, `tgbot/db/enums.py` | 14 таблиц из SPEC |

Middleware по порядку: антиспам на Redis → загрузка пользователя и проверка
доступа → сессия базы.

Правила, которые держит база: один открытый вопрос на ученика, дневной лимит
через уникальный индекс слотов, один верный вариант, владелец один,
один незаконченный тест уровня.

## Команды

```bash
uv run pytest                 # 66 тестов: правила и живые сценарии на Postgres
uv run ruff check .           # линтер
uv run alembic upgrade head   # схема
uv run alembic downgrade base # откат (enum-типы удаляются вручную)
uv run python -m tgbot.tools.import_questions [файл.json ...]
```

Импорт вопросов обновляет записи по `external_key`, не создавая дубликатов и не
теряя историю ответов. Ошибки валидации собираются и показываются списком.

## Развёртывание

Один VPS, 2 ГБ RAM лучше 1 ГБ (на 1 ГБ обязателен swap). Порты Postgres и Redis
наружу не открывать: строку `ports` у `db` и `redis` в `docker-compose.yml` на
сервере убрать. Наружу — только SSH.

```bash
git clone <репозиторий> edu-bot && cd edu-bot
bash scripts/setup_server.sh   # проверит docker, создаст .env с паролями
nano .env                      # BOT_TOKEN и OWNER_ID
docker compose up -d --build
docker compose logs -f --tail=50 bot
```

Порты базы и Redis в серверной конфигурации не публикуются вообще: бот видит
их по внутренней сети Docker. Публикация нужна только на ноутбуке и лежит в
`docker-compose.dev.yml`.

При первом запуске бот сам применяет миграции и, если банк вопросов пуст,
загружает 70 вопросов из образа.

Скрипт заодно проверяет `api.telegram.org`: если с сервера он не открывается,
бот работать не будет, и это видно сразу, а не после сборки.

Контейнер сам применяет миграции перед запуском. Данные лежат в томе
`pg-data`, `docker compose down` их не удаляет.

Бэкап — `scripts/backup.sh` по cron раз в сутки, копию уносить с сервера
(`rclone`, `scp`):

```cron
0 4 * * * cd /root/edu-bot && ./scripts/backup.sh >> /var/log/edu-bot-backup.log 2>&1
```

Восстановление: `gunzip -c db-*.sql.gz | docker compose exec -T db psql -U $DB_USER -d $DB_NAME`.

Напоминания: бот сам считает время до 19:00 по Москве и пишет тем, кто сегодня
не отвечал. Если ученик заблокировал бота, ставится `bot_blocked_at` и
напоминания прекращаются.

## Если что-то не так

### Бот отвечает «Бот доступен по приглашению» владельцу

Теперь в самом отказе виден твой Telegram ID: `Бот доступен по приглашению.
Ваш Telegram ID: 123456789`. Сравни его с тем, что видит процесс:

```bash
cd /opt/education_bot
docker compose exec bot env | grep OWNER_ID
```

Если ID в `.env` другой — поправь и **пересоздай** контейнер (не `restart`:
`env_file` читается только при создании):

```bash
nano .env                 # верный OWNER_ID
docker compose up -d
docker compose logs --tail=30 bot | grep -E 'владелец|отказ'
```

Если ID совпадает, а доступа нет — в базе лежит старый `telegram_id` владельца
(так бывает, если первый запуск был с примером `OWNER_ID` из `.env.example`).
Посмотреть и сразу поправить (подставь свой ID из ответа бота):

```bash
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
select id, telegram_id, role, status from users order by id;
update users set telegram_id = 123456789 where role = 'owner';
select id, telegram_id, role from users;
SQL
```

Перезапуск после этого не нужен: доступ проверяется на каждом сообщении.
Бот при старте тоже синхронизирует `telegram_id` с `OWNER_ID` — в логах это
строка «владелец в базе обновлён».

Отдельная частая ловушка: **правки кода не попадают в контейнер без пересборки**.
После `git pull` нужно `docker compose up -d --build`, иначе работает старый
образ, даже если контейнер «Up». Проверить, что образ свежий:

```bash
docker inspect education_bot-bot-1 --format '{{.Created}}'
```

### В логах «Нет связи с api.telegram.org»

Сервер не видит Telegram. Проверь `curl -sS -o /dev/null -w '%{http_code}\n' https://api.telegram.org/`.
На сервере `PROXY_URL` не нужен: там Telegram открыт напрямую.

## Что дальше

Этапы 2–9 из SPEC закрыты. Осталось: `downgrade` проверить на сервере,
перенести банк вопросов преподавателя в `tgbot/data/questions/`, при
необходимости — веб-админка вместо Telegram.
