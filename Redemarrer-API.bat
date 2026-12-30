@echo off
rem Filewit AI - recopie deploy\.env.prod dans l'API de production (WSL), met a jour les images et redemarre les conteneurs.
rem Chaque etape s'affiche ; un rapport est ecrit dans diagnostic-api.txt a la fin.
cd /d "%~dp0"
set "DISTRO=Ubuntu-24.04"
set "ENVWIN=%~dp0deploy\.env.prod"

echo.
echo [1/6] Demarrage de WSL (%DISTRO%)...
echo       Si rien ne bouge apres 1 minute : fermez cette fenetre, lancez "wsl --shutdown" dans PowerShell, puis relancez ce fichier.
set "WSLOK="
for /f "delims=" %%r in ('wsl -d %DISTRO% -u root -- echo ok 2^>nul') do set "WSLOK=%%r"
if not "%WSLOK%"=="ok" (
  echo WSL ne demarre pas : redemarrez Windows, ou lancez Debloquer-WSL.bat, puis relancez ce fichier.
  pause
  exit /b 1
)
if not exist "%ENVWIN%" (
  echo Fichier introuvable : %ENVWIN%
  pause
  exit /b 1
)
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%ENVWIN%"') do set "ENVWSL=%%p"

echo [2/6] Docker...
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\wsl-docker-ready.sh"') do set "READYWSL=%%p"
wsl -d %DISTRO% -u root -- bash "%READYWSL%"
if errorlevel 1 (
  pause
  exit /b 1
)

echo [3/6] Copie de la configuration (.env.prod)...
wsl -d %DISTRO% -u root -- bash -c "install -m 600 '%ENVWSL%' /opt/documind-prod/.env.prod && grep -E '^(DOMAIN|API_DOMAIN)=' /opt/documind-prod/.env.prod | sed 's/^/      /'"

rem Bascule demandee vers la base PostgreSQL du serveur (fichier deploy\basculer-base-locale.flag) : faite une seule fois.
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\switch-to-localdb.sh"') do set "SWITCHWSL=%%p"
if not exist "%~dp0deploy\basculer-base-locale.flag" goto :apres_bascule
echo [3b] Bascule vers la base PostgreSQL de ce serveur...
wsl -d %DISTRO% -u root -- bash "%SWITCHWSL%" "%ENVWSL%"
if errorlevel 1 goto :apres_bascule
ren "%~dp0deploy\basculer-base-locale.flag" basculer-base-locale.fait
:apres_bascule
set "PROFILE="
for /f "delims=" %%r in ('wsl -d %DISTRO% -u root -- bash -c "grep -q '^DOCUMIND_DATABASE_URL=.*@db:5432' /opt/documind-prod/.env.prod && echo localdb"') do set "PROFILE=--profile localdb"
set "DBSVC="
if defined PROFILE set "DBSVC=db"

echo [4/6] Telechargement des dernieres images (plusieurs minutes si une mise a jour est disponible)...
rem Une API construite sur ce serveur (Mettre-a-jour-API.bat) n'est pas remplacee par l'image publiee, plus ancienne.
wsl -d %DISTRO% -u root -- bash -c "cd /opt/documind-prod && if [ -f .api-local-build ]; then echo '      API construite localement : seule l image web est mise a jour.'; docker compose -f docker-compose.prod.yml --env-file .env.prod %PROFILE% pull web; else docker compose -f docker-compose.prod.yml --env-file .env.prod %PROFILE% pull api worker beat web; fi"

echo [5/6] Redemarrage des conteneurs...
wsl -d %DISTRO% -u root -- bash -c "cd /opt/documind-prod && docker compose -f docker-compose.prod.yml --env-file .env.prod %PROFILE% up -d %DBSVC% && docker compose -f docker-compose.prod.yml --env-file .env.prod %PROFILE% up -d --force-recreate api worker beat web caddy"
rem Relance la tache qui garde WSL actif apres la fermeture de cette fenetre (ancien et nouveau nom).
schtasks /run /tn "Filewit AI - API" >nul 2>&1
schtasks /run /tn "Doctasens AI - API" >nul 2>&1

echo [6/6] Verification (40 s)...
timeout /t 40 >nul
for %%h in (api.filewitai.zirconai.fr api.doctasensai.zirconai.fr) do (
  curl.exe -s -m 15 -o nul -w "      %%h : HTTP %%{http_code}" --resolve %%h:443:127.0.0.1 https://%%h/api/v1/health/live
  echo.
)
echo       (HTTP 200 = certificat et API OK ; HTTP 000 = certificat pas encore obtenu ou API arretee)

wsl -d %DISTRO% -u root -- bash -c "cd /opt/documind-prod && docker compose -f docker-compose.prod.yml --env-file .env.prod %PROFILE% ps -a && echo ===== CADDY && docker compose -f docker-compose.prod.yml --env-file .env.prod logs --no-color --tail 60 caddy && echo ===== API && docker compose -f docker-compose.prod.yml --env-file .env.prod logs --no-color --tail 60 api" > diagnostic-api.txt 2>&1
echo.
echo Termine. Rapport ecrit dans diagnostic-api.txt.
pause
