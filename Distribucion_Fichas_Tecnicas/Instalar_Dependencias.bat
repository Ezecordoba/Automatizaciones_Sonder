@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PY=..\.venv_38_32\Scripts\python.exe"
if not exist "%PY%" (
    echo Falta el entorno compartido. Ejecutar Crear_Entorno.bat en la raiz.
    goto error
)
"%PY%" -c "import sys,struct; sys.exit(0 if sys.version_info[:2]==(3,8) and struct.calcsize('P')==4 else 1)" || goto error
"%PY%" -m pip install -r requirements_distribuidor.txt || goto error
"%PY%" -m pip check || goto error
"%PY%" -c "import fitz; from PIL import Image, ImageCms; print('Dependencias del distribuidor verificadas.')" || goto error
popd
pause
exit /b 0
:error
popd
echo No se pudieron instalar o verificar las dependencias.
pause
exit /b 1
