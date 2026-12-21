# -*- coding: utf-8 -*-
"""Descubrimiento de planillas locales y comprobación de integridad del origen.

No conecta a Google Drive ni mueve los documentos de entrada."""
import hashlib
from pathlib import Path

EXTENSIONES = {'.xlsx', '.ods'}


def listar_planillas(carpeta, incluir_subcarpetas=False):
    """Enumera archivos Excel/ODS reales en la carpeta de origen.

    Omite archivos temporales y permite, opcionalmente, buscar en subcarpetas."""
    if not str(carpeta).strip():
        raise ValueError('Falta ORIGEN.carpeta en configuracion.ini')
    origen = Path(carpeta).expanduser()
    if not origen.is_dir():
        raise FileNotFoundError('No existe la carpeta de estructuras: {}'.format(origen))
    candidatos = origen.rglob('*') if incluir_subcarpetas else origen.iterdir()
    archivos = []
    for ruta in candidatos:
        if (ruta.is_file() and ruta.suffix.lower() in EXTENSIONES
                and not ruta.name.startswith(('~$', '.', '._'))):
            archivos.append(ruta)
    return sorted(archivos, key=lambda p: (str(p).casefold(), str(p)))


def huella_planillas(archivos, config_bytes=b''):
    """Detecta cambios de carpeta, lista, contenido o configuracion entre simular/aplicar."""
    huella = hashlib.sha256()
    huella.update(config_bytes)
    for archivo in archivos:
        ruta = Path(archivo)
        huella.update(str(ruta.resolve()).encode('utf-8'))
        with ruta.open('rb') as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                huella.update(chunk)
    return huella.hexdigest()
