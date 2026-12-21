@echo off
setlocal
cd /d "%~dp0"
set "PY=..\.venv_38_32\Scripts\python.exe"
if not exist "%PY%" set "PY=.venv_38_32\Scripts\python.exe"
if not exist "%PY%" (
    echo ERROR: no se encontro .venv_38_32\Scripts\python.exe.
    pause
    exit /b 1
)
"%PY%" "Panel_Recalculo.py"
