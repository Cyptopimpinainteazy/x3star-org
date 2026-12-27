#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

# Keep the design tokens in sync with the x3star design system in this repo.
if [ -f ../project/tokens.css ]; then
  cp ../project/tokens.css static/tokens.css
fi

if [ ! -f .env ]; then
  read -p "Domain (e.g., x3star.net): " SITE_DOMAIN
  read -p "Main Bigo ID: " MAIN_BIGO_ID
  read -p "Telegram Bot Token (optional): " TG_BOT_TOKEN
  read -p "Admin Telegram Chat ID (optional): " ADMIN_TG_CHAT_ID
  ADMIN_SECRET=$(openssl rand -hex 16)

  cat > .env <<ENV
SITE_DOMAIN=${SITE_DOMAIN:-x3star.net}
ADMIN_SECRET=${ADMIN_SECRET}
MAIN_BIGO_ID=${MAIN_BIGO_ID}
TG_BOT_TOKEN=${TG_BOT_TOKEN}
ADMIN_TG_CHAT_ID=${ADMIN_TG_CHAT_ID}
AGENCY_BRAND_NAME=X3·STAR Creator Network
ENV
fi

docker compose up -d --build
sleep 8
docker compose exec -T worker python auto_seed.py || true
echo "Live at https://${SITE_DOMAIN} | Admin: https://${SITE_DOMAIN}/admin/stats?key=${ADMIN_SECRET}"
