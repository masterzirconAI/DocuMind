@echo off
cd /d "%~dp0"
docker compose stop
echo DocuMind est arrete. Les donnees sont conservees.
pause
