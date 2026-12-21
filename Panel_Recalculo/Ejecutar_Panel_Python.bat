@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv_38_32\Scripts\python.exe" (
    echo ERROR: no se encontro .venv_38_32\Scripts\python.exe.
    pause
    exit /b 1
)
".venv_38_32\Scripts\python.exe" "Panel_Recalculo.py"
