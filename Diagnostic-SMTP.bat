@echo off
rem Filewit AI - verifie si ce serveur peut envoyer des e-mails lui-meme (lecture seule).
rem Resultat a l'ecran et dans diagnostic-smtp.txt (dans ce dossier).
cd /d "%~dp0"
set "DISTRO=Ubuntu-24.04"
for /f "delims=" %%p in ('wsl -d %DISTRO% -u root -- wslpath -a "%~dp0deploy\smtp-diagnostic.sh"') do set "DIAGWSL=%%p"
echo Diagnostic en cours (30 secondes environ)...
wsl -d %DISTRO% -u root -- bash "%DIAGWSL%" zirconai.fr > diagnostic-smtp.txt 2>&1
type diagnostic-smtp.txt
echo.
echo Rapport ecrit dans diagnostic-smtp.txt
pause
