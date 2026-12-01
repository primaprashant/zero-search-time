#!/usr/bin/env bash
# Clone Onyx v5.1.4 into .onyx/ (gitignored), pin images, pull, start, wait for api_server (plan §2).
# Safe to re-run: reuses the clone and .env, only re-pins IMAGE_TAG.
# Usage: scripts/onyx_setup.sh [--no-pull]
set -euo pipefail

ONYX_VERSION=v5.1.4
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ONYX_DIR="$ROOT/.onyx"
COMPOSE_DIR="$ONYX_DIR/deployment/docker_compose"
WAIT_SECS="${ONYX_WAIT_SECS:-1800}"

command -v docker >/dev/null || { echo "docker not found: install Docker Desktop or OrbStack (>= 16 GB memory)" >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "docker daemon not running: start Docker Desktop / OrbStack" >&2; exit 1; }

# 0. An Onyx stack already running from elsewhere (e.g. the official installer in ~/.config/onyx/deployment)
#    shares the compose project name "onyx": never recreate it with our config (different secrets/ports).
other="$(docker ps --filter label=com.docker.compose.project=onyx --format '{{.Label "com.docker.compose.project.working_dir"}}' | sort -u | grep -vx "$COMPOSE_DIR" || true)"
if [ -n "$other" ]; then
  echo "An Onyx stack is already running from: $other — leaving it alone."
  echo "Version: $(curl -s -m 5 http://localhost:3000/api/version || echo unreachable)"
  exit 0
fi

# 1. Clone (or verify) the pinned release.
if [ -d "$ONYX_DIR/.git" ]; then
  have="$(git -C "$ONYX_DIR" describe --tags --exact-match 2>/dev/null || echo unknown)"
  if [ "$have" != "$ONYX_VERSION" ]; then
    echo "re-pinning .onyx from $have to $ONYX_VERSION"
    git -C "$ONYX_DIR" fetch --depth 1 origin tag "$ONYX_VERSION"
    git -C "$ONYX_DIR" checkout -q "$ONYX_VERSION"
  fi
else
  git clone --depth 1 --branch "$ONYX_VERSION" https://github.com/onyx-dot-app/onyx.git "$ONYX_DIR"
fi

# 2. .env from the template once; always pin IMAGE_TAG (never "latest" mid-hackathon).
cd "$COMPOSE_DIR"
[ -f .env ] || cp env.template .env
if grep -q '^IMAGE_TAG=' .env; then
  sed -i.bak "s/^IMAGE_TAG=.*/IMAGE_TAG=$ONYX_VERSION/" .env && rm -f .env.bak
else
  echo "IMAGE_TAG=$ONYX_VERSION" >> .env
fi
echo "IMAGE_TAG=$(grep '^IMAGE_TAG=' .env | cut -d= -f2)"

# 3. Full stack (not Onyx Lite: Lite can't index).
if [ "${1:-}" != "--no-pull" ]; then
  docker compose -f docker-compose.yml pull
fi
docker compose -f docker-compose.yml up -d

# 4. Wait for api_server's healthcheck (alembic migrations on a fresh DB take a few minutes).
cid="$(docker compose -f docker-compose.yml ps -q api_server)"
start=$(date +%s)
while :; do
  status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo missing)"
  elapsed=$(( $(date +%s) - start ))
  [ "$status" = "healthy" ] && break
  if [ "$elapsed" -ge "$WAIT_SECS" ]; then
    echo "api_server not healthy after ${elapsed}s (status: $status)" >&2
    docker compose -f docker-compose.yml ps
    docker compose -f docker-compose.yml logs --tail 50 api_server >&2
    exit 1
  fi
  echo "api_server: $status (${elapsed}s)"
  sleep 10
done

docker compose -f docker-compose.yml ps
echo "Onyx $ONYX_VERSION is up: http://localhost:3000  (API: http://localhost:3000/api)"
echo "Next: admin steps 1-6 in docs/implementation-plan.md §2."
