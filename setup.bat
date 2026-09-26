@echo off
setlocal

cd /d "%~dp0"

echo ==========================================
echo  Trade Document Intelligence - Setup
echo ==========================================

if not exist ".env" (
    echo Creating .env from .env.example...
    copy ".env.example" ".env" >nul
    echo IMPORTANT: edit .env and set GROQ_API_KEY and GEMINI_API_KEY,
    echo or extraction runs on rules only and handwritten documents
    echo come back empty.
)

echo.
echo Installing Python dependencies...
pip install -r requirements.txt
if errorlevel 1 goto :error

echo.
echo Installing frontend dependencies...
cd frontend
call npm install
if errorlevel 1 goto :error
cd ..

echo.
echo Initializing database...
python -m backend.init_db
if errorlevel 1 goto :error

echo.
echo ==========================================
echo  Setup complete. Run run.bat to start.
echo ==========================================
pause
exit /b 0

:error
echo.
echo Setup failed. See the error above.
pause
exit /b 1
