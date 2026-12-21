# -*- coding: utf-8 -*-
"""Selección de hojas y control de avances parciales en TXT.

El TXT de control se guarda en la carpeta [ORIGEN].carpeta_control.
La lectura del JSON antiguo se conserva únicamente para migrar avances;
la aplicación nunca genera ni actualiza archivos JSON.
"""
import csv
import hashlib
import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile


ARCHIVO_AVANCE = 'Seguimiento_Hojas_Pendientes.txt'
ARCHIVO_ANTIGUO_JSON = '.sonder_hojas_procesadas.json'
ENCABEZADOS = ('Archivo Excel', 'Huella SHA256', 'Hoja procesada')
FIRMA_TXT = '# SONDER - CONTROL DE HOJAS PROCESADAS PARCIALMENTE'
CARPETA_CONTROL = 'Control_Importador'
TABLA_ODS = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}table'
NOMBRE_ODS = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}name'


def nombres_hojas(archivo):
    """Lista nombres de las hojas sin leer sus filas; admite Excel y ODS."""
    archivo = Path(archivo)
    if archivo.suffix.lower() == '.xlsx':
        from openpyxl import load_workbook
        libro = load_workbook(str(archivo), read_only=True, data_only=True)
        try:
            return list(libro.sheetnames)
        finally:
            libro.close()
    if archivo.suffix.lower() == '.ods':
        nombres = []
        with ZipFile(str(archivo)) as contenedor:
            with contenedor.open('content.xml') as contenido:
                for evento, nodo in ElementTree.iterparse(contenido, events=('start', 'end')):
                    if evento == 'start' and nodo.tag == TABLA_ODS:
                        nombres.append(nodo.attrib[NOMBRE_ODS])
                    if evento == 'end':
                        nodo.clear()
        return nombres
    raise ValueError('Tipo de archivo no compatible: {}'.format(archivo.name))


def huella_archivo(archivo):
    """Identifica el contenido real para no reutilizar avances de libros modificados."""
    resumen = hashlib.sha256()
    with Path(archivo).open('rb') as entrada:
        for trozo in iter(lambda: entrada.read(1024 * 1024), b''):
            resumen.update(trozo)
    return resumen.hexdigest()


def ruta_avance(carpeta):
    """Determina la ubicación del historial según ``configuracion.ini``.

    ``[ORIGEN] carpeta_control`` admite rutas absolutas, de red y relativas
    a la carpeta del programa. Si no se configura, utiliza una carpeta
    ``Control_Importador`` junto a la carpeta de entrada.
    """
    origen = Path(carpeta).resolve()

    # Se reutiliza el lector de configuración oficial del importador: en un
    # ejecutable PyInstaller localiza el INI junto al .exe, no en _internal.
    from importar_estructuras import leer_config, resolver_ruta, ruta_config

    if ruta_config().is_file():
        configuracion = leer_config()
        carpeta_control = configuracion.get(
            'ORIGEN', 'carpeta_control', fallback=''
        ).strip()
        if carpeta_control:
            destino = Path(resolver_ruta(carpeta_control)).resolve()
            if destino == origen:
                raise ValueError(
                    'ORIGEN.carpeta_control debe ser distinta de ORIGEN.carpeta: '
                    'no guardar el control junto a los Excel.'
                )
            return destino / ARCHIVO_AVANCE

    return origen.parent / CARPETA_CONTROL / ARCHIVO_AVANCE



def _leer_json_anterior(ruta):
    """Lee únicamente el formato legado para migrarlo a TXT."""
    with ruta.open('r', encoding='utf-8') as entrada:
        datos = json.load(entrada)
    if not isinstance(datos, dict) or datos.get('version') != 1:
        raise ValueError('Formato de control antiguo desconocido: {}'.format(ruta))
    archivos = datos.get('archivos', {})
    if not isinstance(archivos, dict):
        raise ValueError('Lista de archivos del control antiguo inválida: {}'.format(ruta))
    return archivos


def _leer_txt(ruta):
    """Recupera avances en formato tabulado sin depender de bibliotecas externas."""
    archivos = {}
    with ruta.open('r', encoding='utf-8-sig', newline='') as entrada:
        lineas = (linea for linea in entrada if not linea.startswith('#'))
        lector = csv.DictReader(lineas, delimiter='\t')
        if lector.fieldnames != list(ENCABEZADOS):
            raise ValueError('Encabezado de control de hojas desconocido: {}'.format(ruta))
        for fila in lector:
            if not fila or None in fila:
                raise ValueError('Fila incompleta en control de hojas: {}'.format(ruta))
            nombre = (fila.get('Archivo Excel') or '').strip()
            huella = (fila.get('Huella SHA256') or '').strip()
            hoja = fila.get('Hoja procesada') or ''
            if not nombre or len(huella) != 64 or not hoja:
                raise ValueError('Fila inválida en control de hojas: {}'.format(ruta))
            if any(c not in '0123456789abcdef' for c in huella.lower()):
                raise ValueError('Huella inválida en control de hojas: {}'.format(ruta))
            anterior = archivos.setdefault(nombre, {'huella': huella, 'hojas': []})
            if anterior['huella'] != huella:
                raise ValueError('Dos versiones de un mismo Excel en {}'.format(ruta))
            if hoja not in anterior['hojas']:
                anterior['hojas'].append(hoja)
    return archivos


def leer_avance(carpeta):
    """Lee el TXT, o migra el antiguo JSON una sola vez sin perder avances."""
    ruta = ruta_avance(carpeta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if ruta.is_file():
        return _leer_txt(ruta)

    origen = Path(carpeta).resolve()
    anteriores = (
        ruta.parent / ARCHIVO_ANTIGUO_JSON,
        origen.parent / CARPETA_CONTROL / ARCHIVO_ANTIGUO_JSON,
        origen / ARCHIVO_ANTIGUO_JSON,
    )
    for anterior in dict.fromkeys(anteriores):
        if not anterior.is_file():
            continue
        avance = _leer_json_anterior(anterior)
        # Solo se retira el JSON antiguo después de registrar el mismo avance.
        escribir_avance(carpeta, avance)
        try:
            anterior.unlink()
        except OSError:
            pass
        return avance
    return {}


def escribir_avance(carpeta, avance):
    """Actualiza atómicamente el TXT; si no hay pendientes no deja un TXT vacío.

    Para no repetir la importación de hojas procesadas parcialmente, el control
    mantiene el nombre del Excel, su firma SHA-256 y cada hoja completada.
    """
    destino = ruta_avance(carpeta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    filas = []
    for nombre, datos in sorted(avance.items()):
        huella = datos.get('huella', '')
        for hoja in sorted(set(datos.get('hojas', []))):
            filas.append((nombre, huella, hoja))

    if not filas:
        if destino.exists():
            destino.unlink()
        return

    temporal = destino.with_name(destino.name + '.temporal.{}'.format(os.getpid()))
    try:
        with temporal.open('w', encoding='utf-8-sig', newline='') as salida:
            salida.write(FIRMA_TXT + '\n')
            salida.write('# Este archivo recuerda hojas ya cargadas de Excel incompletos.\n')
            salida.write('# El historial detallado de operaciones esta en Historial_Carga_*.txt.\n')
            salida.write('# No modificar manualmente.\n')
            escritor = csv.writer(salida, delimiter='\t', lineterminator='\n')
            escritor.writerow(ENCABEZADOS)
            escritor.writerows(filas)
        os.replace(str(temporal), str(destino))
    finally:
        if temporal.exists():
            temporal.unlink()


def _clave_archivo(archivo):
    return str(Path(archivo).resolve()).casefold()


def catalogar(archivos, carpeta_origen):
    """Devuelve las hojas y las ya procesadas, sin consultar la base de datos."""
    avance = leer_avance(carpeta_origen)
    catalogo = []
    for archivo in archivos:
        ruta = Path(archivo).resolve()
        hojas = nombres_hojas(ruta)
        huella = huella_archivo(ruta)
        anterior = avance.get(_clave_archivo(ruta), {})
        hechas = set(anterior.get('hojas', ())) if anterior.get('huella') == huella else set()
        catalogo.append({'ruta': str(ruta), 'nombre': ruta.name, 'hojas': hojas,
                         'procesadas': sorted(hechas & set(hojas)), 'huella': huella})
    return catalogo


def _ruta_destino_disponible(carpeta, nombre):
    carpeta = Path(carpeta)
    candidato = carpeta / nombre
    if not candidato.exists():
        return candidato
    nombre_archivo = Path(nombre)
    sufijo = datetime.now().strftime('%Y%m%d_%H%M%S')
    for numero in range(1, 10000):
        adicional = '' if numero == 1 else '_{}'.format(numero)
        candidato = carpeta / '{}_{}{}{}'.format(nombre_archivo.stem, sufijo,
                                                   adicional, nombre_archivo.suffix)
        if not candidato.exists():
            return candidato
    raise RuntimeError('No se pudo crear un nombre libre para {}'.format(nombre))


def registrar_y_mover(carpeta_origen, carpeta_destino, seleccion, completadas,
                     huellas_anteriores=None, log=lambda msg: None):
    """Marca hojas cargadas y mueve el libro SOLO si están completas todas sus hojas.

    Se invoca después de confirmar la carga; un fallo al mover no revierte ni
    oculta el resultado en la base de datos. Sin destino configurado no mueve.
    """
    avisos = []
    movimientos = []
    if not carpeta_destino or not str(carpeta_destino).strip():
        log('Los archivos permanecen en origen: no se configuró carpeta_procesados.')
        return {'movidos': movimientos, 'avisos': avisos}
    origen = Path(carpeta_origen).resolve()
    destino = Path(carpeta_destino).resolve()
    if origen == destino:
        aviso = 'La carpeta de procesados es igual a la de origen; no se mueven archivos.'
        avisos.append(aviso)
        log('AVISO: ' + aviso)
        return {'movidos': movimientos, 'avisos': avisos}
    try:
        destino.mkdir(parents=True, exist_ok=True)
        avance = leer_avance(origen)
    except Exception as exc:
        aviso = 'No se pudo preparar la carpeta de destino o el control de avance: {}'.format(exc)
        log('AVISO: ' + aviso)
        return {'movidos': movimientos, 'avisos': [aviso]}

    hubo_cambios = False
    listos_para_mover = []
    for ruta_cadena, hojas_elegidas in seleccion.items():
        ruta = Path(ruta_cadena).resolve()
        if not ruta.is_file():
            aviso = '{} ya no se encuentra en la carpeta de origen.'.format(ruta.name)
            avisos.append(aviso)
            continue
        try:
            huella = huella_archivo(ruta)
            esperada = (huellas_anteriores or {}).get(str(ruta))
            if esperada is not None and esperada != huella:
                aviso = '{} cambió durante la carga; se conserva en origen.'.format(ruta.name)
                avisos.append(aviso)
                continue
            hojas = set(nombres_hojas(ruta))
            if not hojas_elegidas or not set(hojas_elegidas).issubset(hojas):
                avisos.append('Las hojas seleccionadas de {} ya no coinciden.'.format(ruta.name))
                continue
            clave = _clave_archivo(ruta)
            anterior = avance.get(clave, {})
            procesadas = (set(anterior.get('hojas', ())) if anterior.get('huella') == huella
                          else set())
            ahora = set(completadas.get(str(ruta), ())) & set(hojas_elegidas)
            procesadas |= ahora
            avance[clave] = {'huella': huella, 'hojas': sorted(procesadas & hojas)}
            hubo_cambios = True
            log('{}: {} de {} hojas completadas.'.format(
                ruta.name, len(procesadas & hojas), len(hojas)))
            if hojas and hojas.issubset(procesadas):
                listos_para_mover.append((ruta, clave))
        except Exception as exc:
            avisos.append('No se pudo registrar el avance de {}: {}'.format(ruta.name, exc))

    if hubo_cambios:
        try:
            escribir_avance(origen, avance)
        except Exception as exc:
            aviso = 'No se pudo guardar el avance de las hojas: {}'.format(exc)
            log('AVISO: ' + aviso)
            return {'movidos': movimientos, 'avisos': avisos + [aviso]}

    for ruta, clave in listos_para_mover:
        try:
            nuevo = _ruta_destino_disponible(destino, ruta.name)
            shutil.move(str(ruta), str(nuevo))
            movimientos.append((str(ruta), str(nuevo)))
            log('Archivo completado y movido: {} -> {}'.format(ruta.name, nuevo))
            avance.pop(clave, None)
        except Exception as exc:
            avisos.append('La carga de {} terminó, pero no se pudo mover: {}'.format(
                ruta.name, exc))
    if movimientos:
        try:
            escribir_avance(origen, avance)
        except Exception as exc:
            avisos.append('No se pudo limpiar el control de avance después del movimiento: {}'.format(exc))
    for aviso in avisos:
        log('AVISO: ' + aviso)
    return {'movidos': movimientos, 'avisos': avisos}
