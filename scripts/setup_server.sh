#!/usr/bin/env bash
# Подготовка сервера: проверки окружения и .env со случайными паролями.
# Запуск из корня проекта: bash scripts/setup_server.sh
set -euo pipefail
cd "$(dirname "$0")/.."

say() { printf '%s\n' "$*"; }

say "== Проверки =="

if ! command -v docker >/dev/null 2>&1; then
  say "Docker не установлен. Поставь: curl -fsSL https://get.docker.com | sh"
  exit 1
fi
say "docker: $(docker --version)"

if ! docker compose version >/dev/null 2>&1; then
  say "Нет docker compose v2 (плагина). Поставь пакет docker-compose-plugin."
  exit 1
fi
say "compose: $(docker compose version --short 2>/dev/null || echo ok)"

if [ -f .env ]; then
  say ".env уже существует — не трогаю."
else
  cp .env.example .env
  db_pass="$(openssl rand -hex 16)"
  redis_pass="$(openssl rand -hex 16)"
  sed -i "s|^DB_PASSWORD=.*|DB_PASSWORD=${db_pass}|" .env
  sed -i "s|^REDIS_PASSWORD=.*|REDIS_PASSWORD=${redis_pass}|" .env
  chmod 600 .env
  say ".env создан, пароли сгенерированы."
fi

mem_kb="$(awk '/MemTotal/ {print $2}' /proc/meminfo)"
swap_kb="$(awk '/SwapTotal/ {print $2}' /proc/meminfo)"
mem_mb=$((mem_kb / 1024))
swap_mb=$((swap_kb / 1024))
say "память: ${mem_mb} МБ, swap: ${swap_mb} МБ"
if [ "$mem_mb" -lt 1500 ] && [ "$swap_mb" -lt 512 ]; then
  say "! Мало памяти и нет swap. Сборка образа может упасть. Сделай swap:"
  say "  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile"
  say "  swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab"
fi

code="$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' https://api.telegram.org/ 2>/dev/null || echo 000)"
if [ "$code" = "000" ]; then
  say "! api.telegram.org недоступен с сервера. Бот не сможет работать."
  say "  Проверь: curl -v https://api.telegram.org/"
else
  say "api.telegram.org отвечает (HTTP ${code})"
fi

say ""
say "== Дальше =="
say "1. Впиши в .env BOT_TOKEN (от @BotFather) и OWNER_ID (свой Telegram ID):"
say "   nano .env"
say "2. Запусти: docker compose up -d --build"
say "3. Смотри логи: docker compose logs -f --tail=50 bot"
say "4. В Telegram: /start, потом /admin"
