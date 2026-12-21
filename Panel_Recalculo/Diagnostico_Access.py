# -*- coding: utf-8 -*-
"""SONDER: comprobar distribucion, drivers y acceso local. Sin ejecutar botones.

El diagnostico no ejecuta UPDATE, INSERT, DELETE, ni procesa la MDB.
Para demostrar el funcionamiento end-to-end usar el panel con una COPIA de prueba.
"""
import configparser
import os
import platform
import shutil
import struct
import subprocess
import sys
from pathlib import Path

CARPETA = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
           else Path(__file__).resolve().parent)
if getattr(sys, 'frozen', False) and CARPETA.name == Path(sys.executable).stem:
    CARPETA = CARPETA.parent
RUTA_INI = CARPETA / 'configuracion.ini'
LIMITE_B4 = 1750000000


def resolver_ruta(valor):
    """Resuelve las rutas desde la carpeta de la distribucion."""
    ruta = Path(valor.strip().strip('"'))
    return (ruta if ruta.is_absolute() else CARPETA / ruta).resolve()


def informe(tipo, mensaje):
    """Imprime un resultado uniforme en consola."""
    print('[{}] {}'.format(tipo, mensaje), flush=True)


def main():
    """Realiza verificaciones de solo lectura y devuelve 1 si falla una esencial."""
    fallas = 0
    avisos = 0
    print('=' * 60)
    print('SONDER | DIAGNOSTICO PREVIO DEL SERVIDOR (SIN RECALCULOS)')
    print('=' * 60)
    print('Windows:', platform.platform())
    print('Distribucion:', CARPETA)
    print('Python incluido:', sys.version.split()[0])
    bits = struct.calcsize('P') * 8
    if bits == 32:
        informe('OK', 'Ejecutable de 32 bits')
    else:
        informe('ERROR', 'El ejecutable no es x86 ({} bits)'.format(bits))
        fallas += 1

    if not RUTA_INI.is_file():
        informe('ERROR', 'Falta configuracion.ini: {}'.format(RUTA_INI))
        fallas += 1
        opciones = None
    else:
        opciones = configparser.ConfigParser(interpolation=None)
        try:
            opciones.read(str(RUTA_INI), encoding='utf-8-sig')
            informe('OK', 'Archivo configuracion.ini leido')
        except Exception as exc:
            informe('ERROR', 'No se puede leer INI: {}'.format(exc))
            fallas += 1
            opciones = None

    base = None
    if opciones is not None:
        valor = opciones.get('RUTAS', 'base_access', fallback='').strip()
        if not valor:
            informe('ERROR', 'Falta [RUTAS] base_access en INI')
            fallas += 1
        else:
            base = resolver_ruta(valor)
            if str(base).startswith('\\') or 'gesina' not in base.stem.lower() or base.suffix.lower() != '.mdb':
                informe('ERROR', 'Ruta MDB no permitida: {}'.format(base))
                fallas += 1
                base = None
            elif not base.is_file():
                informe('ERROR', 'No existe la MDB indicada: {}'.format(base))
                fallas += 1
                base = None
            else:
                size = base.stat().st_size
                if size == 0:
                    informe('ERROR', 'La MDB indicada esta vacia')
                    fallas += 1
                else:
                    informe('OK', 'MDB accesible: {} ({:.3f} GB)'.format(base, size / 1e9))
                if base.with_suffix('.ldb').exists() or base.with_suffix('.laccdb').exists():
                    informe('ERROR', 'Archivo de bloqueo detectado junto a la MDB')
                    fallas += 1
                if size >= LIMITE_B4:
                    informe('AVISO', 'Boton 4 bloqueado por limite de 1,75 GB; compactar MDB')
                    avisos += 1
                try:
                    libres = shutil.disk_usage(str(base.parent)).free
                    requeridos = size * 2 + 512 * 1024 * 1024
                    if libres >= requeridos:
                        informe('OK', 'Espacio libre {:.2f} GB para copias de trabajo'.format(libres / 1e9))
                    else:
                        informe('AVISO', 'Espacio libre {:.2f} GB, se recomienda al menos {:.2f} GB'.format(
                            libres / 1e9, requeridos / 1e9))
                        avisos += 1
                except OSError as exc:
                    informe('AVISO', 'No se pudo comprobar espacio en disco: {}'.format(exc))
                    avisos += 1

    # Verifica que existen las cuatro carpetas PyInstaller --onedir y que
    # cada proceso se puede INICIAR con --help, sin procesar ninguna base.
    for numero in range(1, 5):
        defecto = 'Recalculo_Boton{0}/Recalculo_Boton{0}.exe'.format(numero)
        valor = opciones.get('EJECUTABLES', 'boton_{}'.format(numero), fallback=defecto) if opciones else defecto
        ruta = resolver_ruta(valor)
        if not ruta.is_file():
            informe('ERROR', 'Falta EXE Boton {}: {}'.format(numero, ruta))
            fallas += 1
            continue
        if ruta.suffix.lower() != '.exe':
            informe('ERROR', 'El boton {} no apunta a .exe'.format(numero))
            fallas += 1
            continue
        try:
            r = subprocess.run([str(ruta), '--help'], cwd=str(CARPETA),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=90, universal_newlines=True, errors='replace')
            if r.returncode == 0 and '--base' in r.stdout:
                informe('OK', 'Boton {}: EXE arranca y responde --help'.format(numero))
            else:
                informe('ERROR', 'Boton {}: EXE no inicio correctamente, codigo {}; {}'.format(
                    numero, r.returncode, (r.stdout or '')[-300:]))
                fallas += 1
        except (OSError, subprocess.TimeoutExpired) as exc:
            informe('ERROR', 'Boton {}: error al iniciar: {}'.format(numero, exc))
            fallas += 1

    panel_exe = CARPETA / 'Panel_Recalculo' / 'Panel_Recalculo.exe'
    if panel_exe.is_file():
        informe('OK', 'Panel_Recalculo.exe encontrado')
    else:
        informe('ERROR', 'Falta Panel_Recalculo.exe')
        fallas += 1

    try:
        import pyodbc
        drivers = [nombre for nombre in pyodbc.drivers() if 'access' in nombre.lower()]
        if drivers:
            informe('OK', 'ODBC Access x86 disponible: {}'.format(', '.join(drivers)))
        else:
            informe('ERROR', 'No se encontro Microsoft Access ODBC para x86')
            fallas += 1
    except Exception as exc:
        informe('ERROR', 'No se pudo comprobar pyodbc/ODBC: {}'.format(exc))
        fallas += 1

    encontrado = False
    try:
        import win32com.client
        for progid in ('DAO.DBEngine.36', 'DAO.DBEngine.120'):
            try:
                motor = win32com.client.Dispatch(progid)
                informe('OK', 'DAO x86 registrado: {}'.format(progid))
                encontrado = True
                motor = None
                break
            except Exception as exc:
                informe('INFO', 'Motor {} no disponible: {}'.format(progid, exc))
    except Exception as exc:
        informe('ERROR', 'No se pudo importar win32com: {}'.format(exc))
    if not encontrado:
        informe('ERROR', 'No hay motor DAO x86 para el Boton 4')
        fallas += 1

    print('-' * 60)
    if fallas:
        informe('RESULTADO', '{} problema(s); {} advertencia(s). No ejecutar hasta resolver errores.'.format(
            fallas, avisos))
    elif avisos:
        informe('RESULTADO', 'Diagnostico completado con {} advertencia(s).'.format(avisos))
    else:
        informe('RESULTADO', 'Todas las verificaciones previas pasaron.')
    print('NOTA: esto verifica el arranque y las dependencias, NO los calculos.')
    print('Para validar los cuatro botones, usar el panel sobre una COPIA local descartable.')
    try:
        input('Presiona Enter para cerrar...')
    except EOFError:
        pass
    return 1 if fallas else 0


if __name__ == '__main__':
    sys.exit(main())
