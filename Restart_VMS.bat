@echo off
title Restart VMS Server (Port 8000)
echo Stopping any old VMS server on port 8000...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8000" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a >nul 2>&1
)
timeout /t 1 /nobreak >nul
echo Starting updated VMS server...
cd /d "d:\Backup\VMS"
start "VMS Server" python -m uvicorn app:app --host 127.0.0.1 --port 8000
timeout /t 2 /nobreak >nul
echo VMS Server restarted at http://127.0.0.1:8000
echo Press Ctrl+F5 in your browser!
pause
