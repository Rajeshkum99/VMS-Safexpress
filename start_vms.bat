@echo off
cd /d "D:\Backup\VMS"
if not exist "data" mkdir "data"

REM Check if port 8000 is already listening
netstat -ano | findstr /R ":8000 .*LISTENING" >nul 2>&1
if %errorlevel%==0 (
    exit /b 0
)

"C:\Users\accounts4\.local\bin\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8000 >> "D:\Backup\VMS\data\vms_server.log" 2>&1
