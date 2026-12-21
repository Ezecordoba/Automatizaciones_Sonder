@echo off
setlocal EnableExtensions
cd /d "%~dp0"

rem SONDER / Windows Server 2008 R2 SP1 - misma estructura --onedir que Panel_Actualizaciones.
rem Este BAT se ejecuta en la PC de desarrollo que posee Python 3.8 x86.
rem En la PC de destino NO se instala Python; se copia la distribucion completa.
rem Unifica la compilacion de Recalculo y del generador DBI.

set "ENTORNO=.venv_38_32"
set "PYTHON=%CD%\%ENTORNO%\Scripts\python.exe"
if not exist "%PYTHON%" if exist "%CD%\..\%ENTORNO%\Scripts\python.exe" set "PYTHON=%CD%\..\%ENTORNO%\Scripts\python.exe"
set "DESTINO=dist_Recalculo_Server2008R2_32bits_ONEDIR"
set "TRABAJO=build_Recalculo_32bits_ONEDIR"

echo ==========================================================
echo  SONDER - COMPILAR RECALCULO Y DBI - PYTHON 3.8 x86
echo  PyInstaller ONEDIR - Windows Server 2008 R2
echo ==========================================================
echo.

if not exist "%PYTHON%" (
    where py >nul 2>&1
    if errorlevel 1 (
        echo ERROR: falta .venv_38_32 y el comando py.
        goto error
    )
    py -3.8-32 -c "import sys,struct; assert sys.version_info[:2] == (3,8) and struct.calcsize('P')*8==32"
    if errorlevel 1 (
        echo ERROR: instala Python 3.8.10 de 32 bits en la PC de compilacion.
        goto error
    )
    py -3.8-32 -m venv "%ENTORNO%"
    if errorlevel 1 goto error
)

"%PYTHON%" -c "import sys,struct; assert sys.version_info[:2] == (3,8) and struct.calcsize('P')*8==32; print(sys.version)"
if errorlevel 1 (
    echo ERROR: el entorno no utiliza Python 3.8 de 32 bits.
    goto error
)

echo.
echo Instalando dependencias de Recalculo y DBI...
"%PYTHON%" -m pip install -r "requirements_py38.txt" "pyinstaller==5.13.2" "pyodbc==4.0.39" "pandas==1.5.3" dbf
if errorlevel 1 goto error
"%PYTHON%" -c "import pyodbc,win32com.client,PyInstaller,pandas,dbf; print('Dependencias OK')"
if errorlevel 1 goto error

if not exist "%DESTINO%" (
    mkdir "%DESTINO%"
    if errorlevel 1 goto error
)

echo.
echo [1/7] Compilando Panel_Recalculo...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --windowed --name "Panel_Recalculo" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Panel_Recalculo.py"
if errorlevel 1 goto error

echo [2/7] Compilando Boton 1 - Textiles...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --name "Recalculo_Boton1" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Recalculo_Boton1.py"
if errorlevel 1 goto error

echo [3/7] Compilando Boton 2 - Precios...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --name "Recalculo_Boton2" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Recalculo_Boton2.py"
if errorlevel 1 goto error

echo [4/7] Compilando Boton 3 - Hilos...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --name "Recalculo_Boton3" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Recalculo_Boton3.py"
if errorlevel 1 goto error

echo [5/7] Compilando Boton 4 - Costos DAO...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --hidden-import=win32timezone --hidden-import=pythoncom --hidden-import=pywintypes --hidden-import=Horno_Diferencial_Integrado --name "Recalculo_Boton4" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Recalculo_Boton4.py"
if errorlevel 1 goto error

echo [6/7] Compilando diagnostico de controlador Access...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --hidden-import=win32timezone --hidden-import=pythoncom --hidden-import=pywintypes --name "Diagnostico_Access" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "Diagnostico_Access.py"
if errorlevel 1 goto error

echo [7/7] Compilando Generar_DBI_Costos_PR...
"%PYTHON%" -m PyInstaller --noconfirm --clean --onedir --console --name "Generar_DBI_Costos_PR" --distpath "%DESTINO%" --workpath "%TRABAJO%" --specpath "%TRABAJO%" "armado_dbi_costos.py"
if errorlevel 1 goto error

rem Limpiar exclusivamente herramientas antiguas de comparacion; NO tocar logs, MDB ni INI.
if exist "%DESTINO%\Validar_Modo_Rapido_Boton4" rmdir /S /Q "%DESTINO%\Validar_Modo_Rapido_Boton4"
if exist "%DESTINO%\Validar_Modo_Rapido_Boton4.bat" del /Q "%DESTINO%\Validar_Modo_Rapido_Boton4.bat"
if exist "%DESTINO%\Comparar_Recalculo_Boton4_COMPLETO" rmdir /S /Q "%DESTINO%\Comparar_Recalculo_Boton4_COMPLETO"
if exist "%DESTINO%\Comparar_Recalculo_Boton4_COMPLETO.exe" del /Q "%DESTINO%\Comparar_Recalculo_Boton4_COMPLETO.exe"
if exist "%DESTINO%\Auditoria_Redondeo_Boton4" rmdir /S /Q "%DESTINO%\Auditoria_Redondeo_Boton4"

rem Conservar configuraciones locales existentes al recompilar.
if not exist "%DESTINO%\configuracion.ini" (
    copy /Y "configuracion.ini" "%DESTINO%\configuracion.ini" >nul
    if errorlevel 1 goto error
)
copy /Y "LEEME.txt" "%DESTINO%\LEEME.txt" >nul
if errorlevel 1 goto error
copy /Y "Abrir_Panel_Recalculo.bat" "%DESTINO%\Abrir_Panel_Recalculo.bat" >nul
if errorlevel 1 goto error
copy /Y "Diagnostico_Servidor.bat" "%DESTINO%\Diagnostico_Servidor.bat" >nul
if errorlevel 1 goto error

echo.
echo ==========================================================
echo  COMPILACION CORRECTA - 7 EJECUTABLES
echo  Distribucion: %CD%\%DESTINO%
echo  Configurar configuracion.ini en esa carpeta.
echo  Copiar la carpeta completa a la PC de destino.
echo  Ejecutar Diagnostico_Servidor.bat antes de probar.
echo ==========================================================
pause
exit /b 0

:error
echo.
echo ERROR: compilacion incompleta. Revisar el mensaje previo.
pause
exit /b 1
