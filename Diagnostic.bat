@echo off
cd /d "%~dp0"
(echo === WSL & wsl -l -v & echo === STATUS & wsl --status & echo === VER & ver) > diagnostic-wsl.txt 2>&1
