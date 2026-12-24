@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PY=..\.venv_38_32\Scripts\python.exe"
set "APP=Asignacion_Pedidos_Telas"
if not exist "%PY%" goto error
"%PY%" -c "import sys,struct,customtkinter,win32api,win32com.client,PyInstaller; assert sys.version_info[:2]==(3,8) and struct.calcsize('P')==4" || goto error
"%PY%" -m PyInstaller --clean --noconfirm --onedir --windowed --collect-all customtkinter --hidden-import win32timezone --name %APP% %APP%.py || goto error
copy /Y configuracion.ini "dist\%APP%\" || goto error
echo Copiar toda la carpeta dist\%APP% al servidor.
popd
pause
exit /b 0
:error
echo Error de compilacion. Revisar el entorno compartido .venv_38_32 y los mensajes anteriores.
popd
pause
exit /b 1
