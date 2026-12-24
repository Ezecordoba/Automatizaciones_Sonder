@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PY=..\.venv_38_32\Scripts\python.exe"
if not exist "%PY%" (
    echo Falta el entorno compartido. Ejecutar Crear_Entorno.bat en la raiz.
    goto error
)
"%PY%" -c "import sys,struct; sys.exit(0 if sys.version_info[:2]==(3,8) and struct.calcsize('P')==4 else 1)" || goto error
"%PY%" -c "import fitz; from PIL import Image,ImageCms; import PyInstaller" || goto error_deps
"%PY%" -m PyInstaller --noconfirm --clean --onedir --console --name Distribuidor_Fichas --distpath "." --workpath "build_Distribuidor_32bits_ONEDIR" --collect-all fitz --hidden-import PIL.ImageCms Distribuidor_Fichas.py || goto error
if not exist "Distribuidor_Fichas\Distribuidor_Fichas.exe" goto error
echo Ejecutable generado en Distribuidor_Fichas\Distribuidor_Fichas.exe
echo Mantener la carpeta ONEDIR completa junto al INI privado y a la carpeta de transito.
popd
pause
exit /b 0
:error_deps
echo Ejecutar Instalar_Dependencias.bat y volver a intentar.
:error
popd
echo No se pudo compilar.
pause
exit /b 1
