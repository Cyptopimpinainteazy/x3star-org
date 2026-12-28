#!/usr/bin/env bash
# X3·STAR train stack launcher (web + scout + worker)
set -e
cd ~/bigo-train
export REDIS_URL=redis://localhost:6379
export SITE_DOMAIN=x3star.org
export ADMIN_SECRET=devadmin
export MAIN_BIGO_ID=1091829376

pkill -f "uvicorn main:app" 2>/dev/null || true
pkill -f "scout_bot.py" 2>/dev/null || true
pkill -f "worker.py" 2>/dev/null || true
sleep 1

nohup .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8010 > /tmp/x3-web.log 2>&1 &
echo "web pid: $!"
nohup .venv/bin/python -u scout_bot.py > /tmp/x3-scout.log 2>&1 &
echo "scout pid: $!"
nohup .venv/bin/python -u worker.py > /tmp/x3-worker.log 2>&1 &
echo "worker pid: $!"
sleep 4
curl -s -o /dev/null -w "local app on 8010: %{http_code}\n" http://localhost:8010/
