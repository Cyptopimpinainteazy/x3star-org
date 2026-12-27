#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
mkdir -p backups
TS=$(date +"%Y%m%d_%H%M%S")
docker compose exec -T redis redis-cli BGSAVE > /dev/null
sleep 2
docker compose exec -T redis tar -czf - -C /data . > "backups/redis_${TS}.tar.gz"
find backups -name "redis_*.tar.gz" -type f -mtime +14 -delete
