@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Compilar Importador Sonder - Python 3.8 32 bits

rem Seleccionar el mismo entorno Python que utiliza el importador.
if exist ".venv_38_32\Scripts\python.exe" (
    set "PYTHON_EXE=%CD%\.venv_38_32\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo ==============================================================
echo  SONDER - COMPILACION IMPORTADOR DE ESTRUCTURAS
echo ==============================================================

rem Mantener compatibilidad con el entorno de la empresa.
"%PYTHON_EXE%" -c "import sys,struct; assert sys.version_info[:2] == (3,8), 'Se requiere Python 3.8'; assert struct.calcsize('P') == 4, 'Se requiere Python de 32 bits'"
if errorlevel 1 (
    echo ERROR: usar Python 3.8 de 32 bits.
    pause
    exit /b 1
)

rem Instalar CustomTkinter solo si no se encuentra en el entorno.
"%PYTHON_EXE%" -c "import customtkinter" >nul 2>&1
if errorlevel 1 (
    echo Instalando CustomTkinter 5.2.2...
    "%PYTHON_EXE%" -m pip install "customtkinter==5.2.2"
    if errorlevel 1 (
        echo ERROR: no se pudo instalar CustomTkinter.
        pause
        exit /b 1
    )
)

rem PyInstaller es necesario solo en la computadora donde se compila.
"%PYTHON_EXE%" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo Instalando PyInstaller 5.13.2...
    "%PYTHON_EXE%" -m pip install "pyinstaller==5.13.2"
    if errorlevel 1 (
        echo ERROR: no se pudo instalar PyInstaller.
        pause
        exit /b 1
    )
)

rem Instalar y verificar todas las dependencias del importador.
echo.
echo Verificando dependencias del proyecto...

"%PYTHON_EXE%" -m pip install -r requirements_38.txt

if errorlevel 1 (
    echo ERROR: no se pudieron instalar las dependencias.
    pause
    exit /b 1
)

if not exist "Panel_Importador.py" (
    echo ERROR: falta Panel_Importador.py junto al BAT.
    pause
    exit /b 1
)

rem Si el INI solo se encuentra en el directorio dist anterior,
rem conservar una copia antes de que PyInstaller reemplace esa carpeta.
set "INI_RESPALDO="
if not exist "configuracion.ini" if exist "dist\Carga_Estructuras_Sonder\configuracion.ini" (
    set "INI_RESPALDO=%TEMP%\sonder_config_%RANDOM%_%RANDOM%.ini"
    copy /Y "dist\Carga_Estructuras_Sonder\configuracion.ini" "%INI_RESPALDO%" >nul
)

echo.
echo Compilando la aplicacion con recursos de CustomTkinter...
"%PYTHON_EXE%" -m PyInstaller --noconfirm --clean --onedir --windowed ^
    --name "Carga_Estructuras_Sonder" ^
    --collect-all odf ^
    --collect-all customtkinter ^
    Panel_Importador.py

if errorlevel 1 (
    echo ERROR durante la compilacion.
    pause
    exit /b 1
)

rem Copiar la configuracion actual sin reemplazar su contenido.
if exist "configuracion.ini" (
    copy /Y "configuracion.ini" "dist\Carga_Estructuras_Sonder\configuracion.ini" >nul
) else (
    if defined INI_RESPALDO (
        copy /Y "%INI_RESPALDO%" "dist\Carga_Estructuras_Sonder\configuracion.ini" >nul
        del /Q "%INI_RESPALDO%" >nul 2>&1
    ) else (
        echo ATENCION: copiar configuracion.ini junto al EXE.
    )
)

if exist "LEEME.txt" copy /Y "LEEME.txt" "dist\Carga_Estructuras_Sonder\LEEME.txt" >nul

echo.
echo Compilacion terminada:
echo dist\Carga_Estructuras_Sonder\Carga_Estructuras_Sonder.exe
pause
endlocal
