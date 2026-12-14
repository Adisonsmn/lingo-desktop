@echo off
rem One-time setup: creates a virtual environment, installs dependencies and a .env file.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.10+ from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during installation.
  pause
  exit /b 1
)

if not exist .venv (
  echo Creating virtual environment...
  python -m venv .venv || (pause & exit /b 1)
)

echo Installing dependencies...
.venv\Scripts\python -m pip install --upgrade pip -q
.venv\Scripts\python -m pip install -r requirements.txt -q || (pause & exit /b 1)

if not exist .env (
  copy .env.example .env >nul
  echo.
  echo Created .env - open it and paste your Gemini API key.
)

echo.
echo Setup complete. Start Lingo with run.bat
pause
