@echo off
rem Doctasens AI - recopie deploy\.env.prod dans l'API de production (WSL) et redemarre les conteneurs. Sans droits administrateur.
cd /d "%~dp0"
set "ENVWIN=%~dp0deploy\.env.prod"
for /f "delims=" %%p in ('wsl -d Ubuntu-24.04 -u root -- wslpath -a "%ENVWIN%"') do set "ENVWSL=%%p"
wsl -d Ubuntu-24.04 -u root -- bash -c "install -m 600 '%ENVWSL%' /opt/documind-prod/.env.prod && cd /opt/documind-prod && docker compose -f docker-compose.prod.yml --env-file .env.prod pull api worker beat web && docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --force-recreate api worker beat web caddy"
echo.
echo API redemarree. Patientez une minute, puis lancez Diagnostic-API.bat si besoin.
timeout /t 5 >nul
