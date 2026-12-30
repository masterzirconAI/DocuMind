@echo off
rem Filewit AI - sauvegarde de la base PostgreSQL, des fichiers stockes sur le serveur et de .env.prod.
rem Lancee chaque nuit a minuit par la tache planifiee "Filewit AI - Sauvegarde" (Programmer-Sauvegarde.bat).
rem Destination : Documents\Filewit-Sauvegardes ; 14 jours conserves ; journal : sauvegarde.log dans ce dossier.
cd /d "%~dp0"
set "DISTRO=Ubuntu-24.04"
set "DEST=%USERPROFILE%\Documents\Filewit-Sauvegardes"
if not exist "%DEST%" mkdir "%DEST%"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\backup.sh"') do set "BACKUPWSL=%%p"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%DEST%"') do set "DESTWSL=%%p"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\wsl-docker-ready.sh"') do set "READYWSL=%%p"
echo ===== %date% %time% >> "%DEST%\sauvegarde.log"
wsl -d %DISTRO% -u root -- bash "%READYWSL%" >> "%DEST%\sauvegarde.log" 2>&1
wsl -d %DISTRO% -u root -- env DOCUMIND_DIR=/opt/documind-prod sh "%BACKUPWSL%" "%DESTWSL%" >> "%DEST%\sauvegarde.log" 2>&1
if errorlevel 1 (echo ECHEC de la sauvegarde >> "%DEST%\sauvegarde.log") else (echo OK >> "%DEST%\sauvegarde.log")
