@echo off
rem Filewit AI - cree le compte Pilote decrit dans deploy\compte-pilote.secret.txt (mot de passe temporaire).
cd /d "%~dp0"
set "DISTRO=Ubuntu-24.04"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0scripts\create_pilot.py"') do set "PYWSL=%%p"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\compte-pilote.secret.txt"') do set "DATAWSL=%%p"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\create-pilot.sh"') do set "SHWSL=%%p"
wsl -d %DISTRO% -u root -- bash "%SHWSL%" "%PYWSL%" "%DATAWSL%"
if errorlevel 1 (echo ECHEC.) else (echo Termine.)
pause
