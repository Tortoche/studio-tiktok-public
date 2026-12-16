@echo off
rem Installe le Studio TikTok sur ce PC (double-clic). Relançable sans risque.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0studio\setup\install.ps1"
pause
