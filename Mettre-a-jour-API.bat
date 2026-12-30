@echo off
rem Filewit AI - met l'API de production a jour avec le code de ce dossier (construction locale de l'image),
rem a utiliser tant que GitHub ne publie pas les nouvelles images. Redemarrer-API garde ensuite cette version.
cd /d "%~dp0"
set "DISTRO=Ubuntu-24.04"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\wsl-docker-ready.sh"') do set "READYWSL=%%p"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\build-api-local.sh"') do set "BUILDWSL=%%p"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0backend"') do set "SRCWSL=%%p"
echo [1/2] Docker...
wsl -d %DISTRO% -u root -- bash "%READYWSL%"
echo [2/2] Construction et redemarrage...
wsl -d %DISTRO% -u root -- bash "%BUILDWSL%" "%SRCWSL%"
if errorlevel 1 (echo ECHEC : voir ci-dessus.) else (echo Termine.)
pause
