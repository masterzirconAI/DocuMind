@echo off
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root -- bash -c "cd /opt/documind-prod && docker compose -f docker-compose.prod.yml --env-file .env.prod ps -a && echo ===== API && docker compose -f docker-compose.prod.yml --env-file .env.prod logs --no-color --tail 120 api && echo ===== WORKER && docker compose -f docker-compose.prod.yml --env-file .env.prod logs --no-color --tail 40 worker && echo ===== CADDY && docker compose -f docker-compose.prod.yml --env-file .env.prod logs --no-color --tail 40 caddy" > diagnostic-api.txt 2>&1
echo Diagnostic ecrit dans diagnostic-api.txt
timeout /t 3 >nul
