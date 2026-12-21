@echo off
setlocal
cd /d "%~dp0"
if exist ".venv_38_32\Scripts\python.exe" (
  set "PYTHON_EXE=%CD%\.venv_38_32\Scripts\python.exe"
) else (
  set "PYTHON_EXE=python"
)
"%PYTHON_EXE%" -m pip install -r requirements_38.txt
if errorlevel 1 (
  echo ERROR: verificar Python 3.8 32 bits y acceso a Internet.
  pause
  exit /b 1
)
echo Dependencias instaladas.
pause
