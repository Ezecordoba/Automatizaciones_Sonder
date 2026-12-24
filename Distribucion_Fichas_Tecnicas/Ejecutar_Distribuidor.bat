@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PY=..\.venv_38_32\Scripts\python.exe"
if not exist "%PY%" (
    echo Falta el entorno compartido. Ejecutar Crear_Entorno.bat en la raiz.
    popd
    exit /b 1
)
"%PY%" Distribuidor_Fichas.py %*
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
