@echo off
rem Lance le Studio TikTok et ouvre le navigateur. Fermer cette fenetre arrete le studio.
cd /d "%~dp0"
title Studio TikTok
pnpm dev
if errorlevel 1 pause
