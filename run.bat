@echo off
cd /d "%~dp0"

if not exist ".env" (
    echo .env not found. Run setup.bat first.
    pause
    exit /b 1
)

if not exist "frontend\node_modules" (
    echo frontend\node_modules not found. Run setup.bat first.
    pause
    exit /b 1
)

echo Updating database schema...
python -m backend.init_db
if errorlevel 1 (
    echo Database schema update failed. See the error above.
    pause
    exit /b 1
)

echo Starting backend on http://127.0.0.1:8000 ...
start "Trade Doc Backend" cmd /k "cd /d "%~dp0" && python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"

echo Starting frontend on http://localhost:5173 ...
start "Trade Doc Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

echo Waiting for the frontend to come up...
ping -n 7 127.0.0.1 >nul

start http://localhost:5173

echo.
echo Both servers are running in their own windows.
echo Close those windows (or Ctrl+C inside them) to stop them.
