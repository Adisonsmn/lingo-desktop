@echo off
rem Build dist\Lingo\Lingo.exe (folder build: starts faster than a single-file exe).
cd /d "%~dp0"
.venv\Scripts\python -m pip install -q pyinstaller || exit /b 1
.venv\Scripts\pyinstaller --noconfirm --clean --windowed --name Lingo ^
  --icon assets\icon.ico ^
  --add-data "assets;assets" --collect-data customtkinter ^
  main.py || exit /b 1
if exist .env copy /y .env dist\Lingo\.env >nul
echo.
echo Selesai: dist\Lingo\Lingo.exe
