#!/usr/bin/env bash
# Update the bot on the server: pull main, rebuild the image, restart the container.
# Run it from the repo folder on the server:  ./deploy.sh
# The .env next to it stays as it is, the database lives in the bot-data volume.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  echo ".env is missing - copy .env.example to .env and fill it in first" >&2
  exit 1
fi

git pull --ff-only
docker compose up -d --build --remove-orphans
# Old images of this project only, other projects on the host are left alone
docker image prune -f --filter "label=com.docker.compose.project=$(basename "$PWD")" >/dev/null || true

docker compose ps
echo "--- last log lines ---"
sleep 5
docker compose logs --tail=25 bot
