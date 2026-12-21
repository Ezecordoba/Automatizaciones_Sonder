@echo off
setlocal
cd /d "%~dp0"
if not exist "Panel_Recalculo\Panel_Recalculo.exe" (
    echo ERROR: falta Panel_Recalculo\Panel_Recalculo.exe
    echo Compila primero con Compilar_Recalculo_32bits_ONEDIR.bat.
    pause
    exit /b 1
)
start "" "Panel_Recalculo\Panel_Recalculo.exe"
