@echo off
rem Starts the local web interface (http://127.0.0.1:8501). Double-click or run from a terminal.
rem Extra arguments are passed on, e.g.: carteira.bat --port 8600
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
    echo Ambiente virtual .venv nao encontrado. Crie com:
    echo   python -m venv .venv ^&^& .venv\Scripts\pip install -e .[dev]
    pause
    exit /b 1
)
call ".venv\Scripts\activate.bat"
carteira ui %*
if errorlevel 1 pause
endlocal
