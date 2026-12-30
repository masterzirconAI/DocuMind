@echo off
rem Filewit AI - cree les organisations de demonstration decrites dans deploy\jeu-de-donnees.secret.json
rem (comptes, mots de passe, roles). Relancable : ce qui existe deja est conserve.
cd /d "%~dp0"
set "DISTRO=Ubuntu-24.04"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0scripts\seed_demo_tenants.py"') do set "SEEDWSL=%%p"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\jeu-de-donnees.secret.json"') do set "DATAWSL=%%p"
echo Chargement du jeu de donnees dans la base de production...
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\load-demo-data.sh"') do set "LOADWSL=%%p"
wsl -d %DISTRO% -u root -- bash "%LOADWSL%" "%SEEDWSL%" "%DATAWSL%"
if errorlevel 1 (echo ECHEC du chargement.) else (echo Termine.)
pause
