@echo off
rem Filewit AI - debloque WSL (droits administrateur demandes).
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File ""%~dp0Debloquer-WSL.ps1""'"
