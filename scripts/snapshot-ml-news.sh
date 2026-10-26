#!/usr/bin/env bash
# Резервный снимок полнотекстовых новостей для ML: data/news-ml-snapshot/news.csv.
# news-collector загружает его в news_input_versions, если источники недоступны и в БД ещё нет ни одной новости.
#
# Нужен исходящий HTTPS к источникам из services/go-api/config/sources.yaml и собранный образ (docker compose build).
# Запуск из корня репозитория, на Linux и в Git Bash на Windows:
#   bash scripts/snapshot-ml-news.sh                                 # все источники, последние 7 дней
#   bash scripts/snapshot-ml-news.sh -source cbr_press,cbr_events    # только выбранные источники
# Аргументы передаются cmd/parser (по умолчанию -period week -limit-per-source 25 -max-pages 1).
# Затем закоммитить data/news-ml-snapshot/news.csv (о правах на тексты — data/news-ml-snapshot/README.md).
set -euo pipefail

cd "$(dirname "$0")/.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
# Git Bash: docker на Windows ждёт путь вида C:/..., а MSYS не должен переписывать /work.
host_work="$(cd "$work" && (pwd -W 2>/dev/null || pwd))"
export MSYS_NO_PATHCONV=1

status=0
docker compose run --rm --no-deps --user "$(id -u):$(id -g)" \
  -v "${host_work}:/work" --entrypoint /app/parser news-collector \
  -storage csv -output /work/news.csv -ml-output /work/news.ml.jsonl \
  -sources /app/config/sources.yaml -period week -limit-per-source 25 -max-pages 1 "$@" || status=$?
# Недоступный источник даёт ненулевой код, но статьи остальных сохранены.
if [ ! -s "$work/news.csv" ]; then
  echo "parser saved no news (exit $status); snapshot unchanged" >&2
  exit 1
fi
cp "$work/news.csv" data/news-ml-snapshot/news.csv
echo "saved data/news-ml-snapshot/news.csv (parser exit $status)"
