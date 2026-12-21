@echo off
setlocal
cd /d "%~dp0"
if not exist "Diagnostico_Access\Diagnostico_Access.exe" (
    echo ERROR: falta Diagnostico_Access.exe.
    pause
    exit /b 1
)
"Diagnostico_Access\Diagnostico_Access.exe"
