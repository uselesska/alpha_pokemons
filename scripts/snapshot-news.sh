#!/usr/bin/env bash
# Резервный снапшот новостей: выгрузить новости из БД docker compose в data/news-snapshot
# (заголовок, анонс до 500 символов, ссылка; полные тексты изданий не сохраняются).
#
# Нужен запущенный стек (docker compose up), в котором сервис ingest уже собрал новости.
# Запуск из корня репозитория, на Linux и в Git Bash на Windows:
#   bash scripts/snapshot-news.sh            # новости за 30 дней
#   bash scripts/snapshot-news.sh -days 7
# Затем закоммитить data/news-snapshot. Ингест загрузит снапшот сам, если при старте в БД нет новостей.
set -euo pipefail

cd "$(dirname "$0")/.."
# Git Bash: docker на Windows ждёт путь вида C:/..., а MSYS не должен переписывать /snapshot.
host_dir="$(pwd -W 2>/dev/null || pwd)/data/news-snapshot"
export MSYS_NO_PATHCONV=1

docker compose run --rm --no-deps --user "$(id -u):$(id -g)" \
  -v "${host_dir}:/snapshot" \
  ingest -export /snapshot "$@"
