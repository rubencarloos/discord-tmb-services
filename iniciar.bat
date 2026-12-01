@echo off
cd /d "%~dp0"
if not exist .venv (
    echo Creando entorno de Python...
    python -m venv .venv
)
call .venv\Scripts\activate.bat
echo Instalando dependencias...
python -m pip install -q --disable-pip-version-check -r requirements.txt
if not exist .env (
    copy .env.example .env >nul
    echo.
    echo Se ha creado el archivo .env. Pon tu token, guarda y vuelve a ejecutar iniciar.bat
    notepad .env
    pause
    exit /b
)
python bot.py
pause
