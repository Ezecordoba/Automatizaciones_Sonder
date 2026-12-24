@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PY=.venv_38_32\Scripts\python.exe"
if not exist "requirement.txt" (
    echo ERROR: falta requirement.txt junto a este BAT.
    goto error
)
if exist "%PY%" goto instalar
echo Creando entorno compartido de Python 3.8 x86...
py -3.8-32 -m venv .venv_38_32
if errorlevel 1 (
    echo Instala Python 3.8.10 de 32 bits con Python Launcher, pip y Tcl/Tk.
    goto error
)
:instalar
"%PY%" -c "import sys,struct; sys.exit(0 if sys.version_info[:2]==(3,8) and struct.calcsize('P')==4 else 1)"
if errorlevel 1 (
    echo ERROR: entorno incompatible. Renombra .venv_38_32 de la raiz y vuelve a intentar.
    goto error
)
"%PY%" -m pip install --upgrade "pip<25" "setuptools<76" wheel || goto error
"%PY%" -m pip install -r requirement.txt || goto error
"%PY%" -m pip check || goto error
"%PY%" -c "import tkinter, customtkinter, openpyxl, odf, requests, dbf, numpy, pandas, pyodbc, win32com.client, pywintypes, PyInstaller, fitz; from PIL import Image, ImageCms; print('Dependencias de Python verificadas.')"
if errorlevel 1 goto error
"%PY%" -c "import pyodbc; print('ODBC Access x86 disponible.' if any('access' in d.lower() and 'mdb' in d.lower() for d in pyodbc.drivers()) else 'AVISO: falta el controlador ODBC de Access de 32 bits para MDB.')"
if errorlevel 1 goto error
echo Entorno configurado en %PY%
echo Verifica tambien Access DAO de 32 bits y las rutas de los archivos INI.
popd
pause
exit /b 0
:error
echo No se pudo preparar el entorno. Revisa el mensaje anterior.
popd
pause
exit /b 1
