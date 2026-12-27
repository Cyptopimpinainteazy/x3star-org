#!/usr/bin/env bash
# Deployment health check: containers, Redis, FastAPI routes, Playwright.
# Run right after `docker compose up -d --build`.
set -e
cd "$(dirname "$0")"

source .env 2>/dev/null || true
DOMAIN=${SITE_DOMAIN:-localhost}

echo "=========================================="
echo "  X3·STAR TRAIN — DEPLOYMENT HEALTH CHECK"
echo "=========================================="

echo "1. Checking Docker containers..."
for svc in web worker bot scout redis; do
  STATUS=$(docker compose ps --format "{{.State}}" $svc 2>/dev/null || echo "missing")
  if [ "$STATUS" != "running" ]; then
    echo "   FAIL: service '$svc' is NOT running (status: $STATUS)"
    exit 1
  else
    echo "   OK: $svc is running"
  fi
done

echo "2. Checking Redis database..."
REDIS_PONG=$(docker compose exec -T redis redis-cli ping)
if [ "$REDIS_PONG" == "PONG" ]; then
  echo "   OK: Redis responding (PONG)"
else
  echo "   FAIL: Redis did not respond"
  exit 1
fi

echo "3. Checking FastAPI routes..."
HOME_CODE=$(docker compose exec -T web curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/)
RAID_CODE=$(docker compose exec -T web curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/api/raid/status)
SCOUT_CODE=$(docker compose exec -T web curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/scouts)

echo "   GET /                -> HTTP $HOME_CODE"
echo "   GET /api/raid/status -> HTTP $RAID_CODE"
echo "   GET /scouts          -> HTTP $SCOUT_CODE"

for code in "$HOME_CODE" "$RAID_CODE" "$SCOUT_CODE"; do
  if [ "$code" != "200" ]; then
    echo "   FAIL: expected HTTP 200"
    exit 1
  fi
done

echo "4. Checking Playwright Chromium in worker..."
docker compose exec -T worker python -c "from playwright.sync_api import sync_playwright; print('   OK: Playwright imported cleanly')"

echo "=========================================="
echo "  ALL SYSTEMS GREEN"
echo "  Public URL: https://${DOMAIN}"
echo "  Admin URL:  https://${DOMAIN}/admin/stats?key=${ADMIN_SECRET}"
echo "=========================================="
