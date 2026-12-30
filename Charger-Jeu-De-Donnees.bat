@echo off
rem Filewit AI - cree les organisations de demonstration decrites dans deploy\jeu-de-donnees.secret.json
rem (comptes, mots de passe, roles). Relancable : ce qui existe deja est conserve.
cd /d "%~dp0"
set "DISTRO=Ubuntu-24.04"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0scripts\seed_demo_tenants.py"') do set "SEEDWSL=%%p"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\jeu-de-donnees.secret.json"') do set "DATAWSL=%%p"
echo Chargement du jeu de donnees dans la base de production...
wsl -d %DISTRO% -u root -- bash -c "cd /opt/documind-prod && C='docker compose -f docker-compose.prod.yml --env-file .env.prod --profile localdb' && $C cp '%SEEDWSL%' api:/tmp/seed_demo_tenants.py && $C cp '%DATAWSL%' api:/tmp/seed.json && $C exec -T -e PYTHONPATH=/app api python /tmp/seed_demo_tenants.py /tmp/seed.json; rc=$?; $C exec -T api rm -f /tmp/seed.json /tmp/seed_demo_tenants.py; exit $rc"
if errorlevel 1 (echo ECHEC du chargement.) else (echo Termine.)
pause
