@echo off
title DocuMind (WSL) - laissez cette fenetre ouverte
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root -- true >nul 2>&1
if errorlevel 1 (
  echo ==^> Installation d'Ubuntu 24.04 dans WSL (une seule fois, quelques minutes^)...
  wsl --install -d Ubuntu-24.04 --no-launch
  wsl -d Ubuntu-24.04 -u root -- true
  if errorlevel 1 (
    echo.
    echo Ubuntu n'a pas pu demarrer. Redemarrez l'ordinateur si Windows le demande, puis relancez ce fichier.
    pause
    exit /b 1
  )
)
start "" cmd /c "for /l %%i in (1,1,900) do (timeout /t 2 >nul & curl -s -o nul http://localhost:8080 && start http://localhost:8080 && exit)"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash scripts/wsl-documind.sh
echo.
echo DocuMind s'est arrete.
pause
