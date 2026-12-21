@echo off
setlocal EnableExtensions DisableDelayedExpansion

rem ==========================================================
rem CALENDARIO ACCESS - EJECUCION AUTOMATICA / PROGRAMADA
rem Guardar este BAT, el PY y el INI en la misma carpeta.
rem Usar el entorno compartido si esta instalado.
rem ==========================================================

set "CARPETA=%~dp0"
set "SCRIPT=%CARPETA%Actualizar_Calendario.py"
set "INI=%CARPETA%Configuracion_Calendario.ini"
set "PYTHON_EXE=C:\Users\ADMIN\AppData\Local\Programs\Python\Python314\python.exe"
if exist "%CARPETA%..\.venv_38_32\Scripts\python.exe" set "PYTHON_EXE=%CARPETA%..\.venv_38_32\Scripts\python.exe"
set "LOGDIR=%CARPETA%logs"
set "LOG=%LOGDIR%\Actualizar_Calendario.log"

if not exist "%LOGDIR%" mkdir "%LOGDIR%"

echo.>> "%LOG%"
echo ============================================================>> "%LOG%"
echo INICIO: %date% %time%>> "%LOG%"

if not exist "%PYTHON_EXE%" (
    echo ERROR: No existe Python: "%PYTHON_EXE%".>> "%LOG%"
    exit /b 2
)
if not exist "%SCRIPT%" (
    echo ERROR: No existe el script: "%SCRIPT%".>> "%LOG%"
    exit /b 3
)
if not exist "%INI%" (
    echo ERROR: No existe Configuracion_Calendario.ini.>> "%LOG%"
    exit /b 4
)

pushd "%CARPETA%"
if errorlevel 1 (
    echo ERROR: No se pudo abrir carpeta "%CARPETA%".>> "%LOG%"
    exit /b 5
)

"%PYTHON_EXE%" -u "%SCRIPT%" >> "%LOG%" 2>&1
set "CODIGO=%ERRORLEVEL%"

popd

echo FIN: %date% %time% - Codigo de salida: %CODIGO%>> "%LOG%"
if not "%CODIGO%"=="0" echo ERROR: revisar el log.>> "%LOG%"

exit /b %CODIGO%
