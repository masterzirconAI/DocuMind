@echo off
title Doctasens AI (WSL) - laissez cette fenetre ouverte
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root -- true >nul 2>&1
if %errorlevel% equ 0 goto run
echo ==^> Installation d'Ubuntu 24.04 dans WSL, une seule fois, quelques minutes...
wsl --install -d Ubuntu-24.04 --no-launch > "%~dp0wsl-install.log" 2>&1
type "%~dp0wsl-install.log"
wsl -d Ubuntu-24.04 -u root -- true
if %errorlevel% equ 0 goto run
echo.
echo Ubuntu n'a pas pu demarrer. Redemarrez l'ordinateur si Windows le demande, puis relancez ce fichier.
pause
exit /b 1
:run
start "" /min cmd /c "for /l %%i in (1,1,900) do (timeout /t 2 >nul & curl -s -o nul http://localhost:8080 && start http://localhost:8080 && exit)"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash -c "bash scripts/wsl-documind.sh 2>&1 | tee documind-launch.log"
echo.
echo Doctasens AI s'est arrete.
pause
