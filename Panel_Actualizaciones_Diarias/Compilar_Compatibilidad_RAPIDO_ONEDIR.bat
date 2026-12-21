@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "BITS=%~1"
if "%BITS%"=="32" (
    set "PYTAG=-3.8-32"
) else if "%BITS%"=="64" (
    set "PYTAG=-3.8-64"
) else (
    echo ERROR: ejecuta Compilar_32bits_RAPIDO_ONEDIR.bat
    pause
    exit /b 1
)

set "ENTORNO=.venv_38_%BITS%"
set "DESTINO=dist_2008R2_%BITS%bits_ONEDIR"
set "TRABAJO=build_2008R2_%BITS%bits_ONEDIR"

echo ==============================================================
echo  SONDER - COMPILACION PARA WINDOWS SERVER 2008 R2 SP1
 echo  Python 3.8 - %BITS% bits
 echo ==============================================================
echo.

where py >nul 2>&1
if errorlevel 1 (
    echo ERROR: falta el Python Launcher "py".
    echo Instala Python 3.8.10 con "py launcher" en Windows.
    goto error
)

py %PYTAG% -c "import sys,struct; assert sys.version_info[:2] == (3,8); assert struct.calcsize('P')*8 == %BITS%; print('Python compatible:',sys.version)"
if errorlevel 1 (
    echo ERROR: falta Python 3.8 de %BITS% bits.
    echo Instalalo sin desinstalar Python 3.14.
    goto error
)

if not exist "%ENTORNO%\Scripts\python.exe" (
    echo Creando entorno virtual independiente...
    py %PYTAG% -m venv "%ENTORNO%"
    if errorlevel 1 goto error
)
set "PYTHON=%CD%\%ENTORNO%\Scripts\python.exe"

"%PYTHON%" -m pip install --upgrade "pip<25" "setuptools<76" wheel
if errorlevel 1 goto error
"%PYTHON%" -m pip install -r "requirements_py38.txt"
if errorlevel 1 goto error

echo.
echo Comprobando imports y version...
"%PYTHON%" -c "import sys,struct,pyodbc,win32com.client,PyInstaller; assert sys.version_info[:2]==(3,8); assert struct.calcsize('P')*8==%BITS%; print('pyodbc',pyodbc.version,'PyInstaller',PyInstaller.__version__)"
if errorlevel 1 goto error

if not exist "%DESTINO%" mkdir "%DESTINO%"

rem TODOS los ejecutables se compilan con el MISMO Python 3.8 y arquitectura.
rem Dejar console habilitada para los procesos. El panel oculta sus ventanas.

echo.
echo [1/6] Panel...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --windowed --name "Panel_Actualizaciones" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Panel_Actualizaciones.py"
if errorlevel 1 goto error

echo [2/6] Pedidos, etapa 1...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --name "Actualizacion_Pedidos" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Actualizacion_Pedidos.py"
if errorlevel 1 goto error

echo [3/6] Pedidos, etapa 2 (DAO)...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --hidden-import=win32timezone --name "Actualizacion_Tablas_Pedidos" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Actualizacion_Tablas_Pedidos.py"
if errorlevel 1 goto error

echo [4/6] General, etapa 1...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --name "Actualizacion_General" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Actualizacion_General.py"
if errorlevel 1 goto error

echo [5/6] General, etapa 2 (DAO)...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --hidden-import=win32timezone --name "Actualizacion_Tablas" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Actualizacion_Tablas.py"
if errorlevel 1 goto error

echo [6/6] Diagnostico de Access, solo lectura (opcional)...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --hidden-import=win32timezone --name "Diagnostico_Access" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Diagnostico_Access.py"
if errorlevel 1 goto error

if not exist "%DESTINO%\configuracion.ini" (
    echo ATENCION: Configura "%DESTINO%\configuracion.ini" para BASE DE PRUEBA.
    copy /Y "configuracion.ini" "%DESTINO%\configuracion.ini" >nul
)
copy /Y "LEEME_ONEDIR.txt" "%DESTINO%\LEEME_ONEDIR.txt" >nul

copy /Y "Diagnostico_Servidor.bat" "%DESTINO%\Diagnostico_Servidor.bat" >nul

echo.
echo ==============================================================
echo Compilacion finalizada. Carpeta: %CD%\%DESTINO%
echo Copiar la carpeta completa, no solo el panel.
echo PRIMERO ejecutar Diagnostico_Servidor.bat en el equipo antiguo.
echo Solo despues probar sobre copia de Access.
echo ==============================================================
pause
exit /b 0

:error
echo.
echo ERROR en compilacion. Revisa el mensaje anterior.
pause
exit /b 1
