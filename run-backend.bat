@echo off
title AI Trader - Backend
cd /d "%~dp0"
powershell -ExecutionPolicy RemoteSigned -File "start-backend.ps1" -Dev
pause
