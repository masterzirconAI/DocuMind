@echo off
rem Filewit AI - programme la sauvegarde chaque nuit a minuit, puis en fait une tout de suite.
cd /d "%~dp0"
echo [1/2] Tache planifiee "Filewit AI - Sauvegarde" (tous les jours a 00:00)...
schtasks /create /f /tn "Filewit AI - Sauvegarde" /sc daily /st 00:00 /tr "\"%~dp0Sauvegarder-Base.bat\""
schtasks /query /tn "Filewit AI - Sauvegarde" /fo list | findstr /i /c:"Prochaine" /c:"Next Run" /c:"Statut" /c:"Status"
echo.
echo [2/2] Premiere sauvegarde maintenant (une a deux minutes)...
call "%~dp0Sauvegarder-Base.bat"
echo.
echo Dernieres lignes du journal :
powershell -NoProfile -Command "Get-Content \"$env:USERPROFILE\Documents\Filewit-Sauvegardes\sauvegarde.log\" -Tail 6; Get-ChildItem \"$env:USERPROFILE\Documents\Filewit-Sauvegardes\" | Sort-Object LastWriteTime -Descending | Select-Object -First 4 Name, Length | Format-Table -AutoSize"
echo.
pause
