# -*- coding: utf-8 -*-
"""Lectura y validación de archivos .xlsx y .ods para estructuras Sonder.

Convierte cada fila a Estructura; separa producto/modelo/tela/color y conserva
códigos alfanuméricos y ceros a la izquierda. No modifica las planillas."""
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable, List, Tuple

COLUMNAS = (
    'cod_prod', 'cod_material', 'cod_sub_material', 'color', 'talle',
    'm2', 'm', 'cantidad', 'moldes', 'ancho_vtc'
)
CAMPOS_NUM = ('m2', 'm', 'cantidad', 'moldes', 'ancho_vtc')


@dataclass
class Estructura:
    """Fila normalizada del Excel/ODS y su identificación completa de prenda.

    Preserva los códigos como cadenas y las medidas como Decimal."""
    archivo: str
    hoja: str
    fila: int
    cod_prod: str
    cod_producto: str
    cod_modelo: str
    cod_tela: str
    cod_talle: str
    cod_color: str
    letra: str
    cod_material: str
    cod_sub_material: str
    color: str
    m2: Decimal
    m: Decimal
    cantidad: Decimal
    moldes: Decimal
    ancho_vtc: Decimal

    def clave(self):
        """Devuelve la clave completa de prenda y material, incluido ancho_vtc."""
        return (self.cod_producto, self.cod_modelo, self.cod_tela,
                self.cod_talle, self.cod_color, self.letra,
                self.cod_material, self.cod_sub_material, self.color,
                self.ancho_vtc)

    def valores(self):
        """Devuelve las cuatro medidas útiles para detectar duplicados conflictivos."""
        return (self.m2, self.m, self.cantidad, self.moldes)

    def ubicacion(self):
        """Describe archivo, hoja y fila para mensajes de errores."""
        return '{} / {} / fila {}'.format(self.archivo, self.hoja, self.fila)


def _txt(valor):
    """Transforma valores de celdas en texto sin convertir enteros en 1.0."""
    if valor is None:
        return ''
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, Decimal) and valor == valor.to_integral_value():
        return str(int(valor))
    return str(valor).strip()


def _cod(valor, ancho=3, etiqueta='codigo'):
    """Normaliza códigos a mayúsculas y rellena ceros iniciales cuando corresponde."""
    v = _txt(valor).upper()
    if not v:
        raise ValueError('{} vacio'.format(etiqueta))
    if v.isdigit():
        if len(v) > ancho:
            raise ValueError('{} excede {} caracteres: {}'.format(etiqueta, ancho, v))
        return v.zfill(ancho)
    if len(v) != ancho:
        raise ValueError('{} debe tener {} caracteres: {}'.format(etiqueta, ancho, v))
    if not re.fullmatch(r'[A-Z0-9]+', v):
        raise ValueError('{} invalido: {}'.format(etiqueta, v))
    return v


def _num(valor, nombre):
    """Convierte medidas a Decimal y rechaza valores negativos o no numéricos."""
    v = _txt(valor)
    if not v:
        return Decimal('0')
    v = v.replace(',', '.')
    try:
        n = Decimal(v)
    except InvalidOperation:
        raise ValueError('{} no es numerico: {}'.format(nombre, v))
    if not n.is_finite() or n < 0:
        raise ValueError('{} debe ser mayor o igual a cero'.format(nombre))
    return n


def separar_producto(valor):
    """Admite 025Q18667, 021 AE BG 13 y 050 Q1 IG C-50."""
    v = re.sub(r'[\s-]+', '', _txt(valor).upper())
    if len(v) == 10 and v[7] == 'C':
        v = v[:7] + v[8:]
    if len(v) != 9 or not re.fullmatch(r'\d{3}[A-Z0-9]{6}', v):
        raise ValueError('cod_prod invalido: {!r} (esperado 050Q1IG50)'.format(valor))
    return v[0:3], v[3:5], v[5:7], v[7:9]


def leer_xlsx(ruta, hojas_elegidas=None):
    """Recorre todas las hojas XLSX en modo solo lectura con openpyxl.

    Extrae únicamente las diez columnas del formato de estructuras."""
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise RuntimeError('Falta openpyxl. Instalar dependencias con Instalar_dependencias.bat')
    wb = load_workbook(str(ruta), read_only=True, data_only=True)
    try:
        for sh in wb.worksheets:
            if hojas_elegidas is not None and sh.title not in hojas_elegidas:
                continue  # Evita leer las filas de hojas sin seleccionar.
            def filas():
                # Solo existen 10 columnas de entrada. Algunas hojas tienen
                # formato hasta columnas muy lejanas: no cargarlas en memoria.
                for r in sh.iter_rows(max_col=10, values_only=True):
                    yield list(r)
            yield sh.title, list(filas())
    finally:
        wb.close()


def _ods_valor(celda):
    """Extrae el valor de una celda ODS según su tipo declarado."""
    from odf import teletype
    tipo = celda.getAttribute('valuetype')
    if tipo in ('float', 'currency', 'percentage'):
        return celda.getAttribute('value')
    if tipo == 'boolean':
        return celda.getAttribute('booleanvalue')
    if tipo == 'date':
        return celda.getAttribute('datevalue')
    return teletype.extractText(celda).strip()


def leer_ods(ruta, hojas_elegidas=None):
    """Lee hojas ODS y expande filas/columnas repetidas, con un límite de seguridad."""
    try:
        from odf.opendocument import load
        from odf.namespaces import TABLENS
    except ImportError:
        raise RuntimeError('Falta odfpy. Instalar dependencias con Instalar_dependencias.bat')
    doc = load(str(ruta))
    for sh in doc.spreadsheet.childNodes:
        if getattr(sh, "qname", None) != (TABLENS, "table"):
            continue
        nombre = sh.getAttribute('name')
        if hojas_elegidas is not None and nombre not in hojas_elegidas:
            continue
        filas = []
        for fila in sh.childNodes:
            if getattr(fila, "qname", None) != (TABLENS, "table-row"):
                continue
            row = []
            for celda in fila.childNodes:
                if getattr(celda, "qname", None) in ((TABLENS, "table-cell"), (TABLENS, "covered-table-cell")):
                    rep = int(celda.getAttribute('numbercolumnsrepeated') or 1)
                    if len(row) < 10:
                        valor = _ods_valor(celda) if celda.qname == (TABLENS, "table-cell") else None
                        row.extend([valor] * min(rep, 10 - len(row)))
            rep_filas = int(fila.getAttribute('numberrowsrepeated') or 1)
            # Las planillas ODS suelen terminar con cientos de miles de filas vacias repetidas.
            if not any(_txt(v) for v in row) and rep_filas > 1000:
                break
            for _ in range(min(rep_filas, max(0, 100000 - len(filas)))):
                filas.append(row)
            if len(filas) >= 100000:
                break
        yield nombre, filas


def leer_libro(ruta, hojas_elegidas=None):
    """Selecciona el lector apropiado según la extensión .xlsx o .ods."""
    ruta = Path(ruta)
    if ruta.suffix.lower() == '.xlsx':
        return leer_xlsx(ruta, hojas_elegidas=hojas_elegidas)
    if ruta.suffix.lower() == '.ods':
        return leer_ods(ruta, hojas_elegidas=hojas_elegidas)
    raise ValueError('Formato no soportado: {}'.format(ruta.suffix))


# -- NORMALIZACIÓN FINAL Y CONTROL DE DUPLICADOS --
def leer_estructuras(archivos, fila_encabezado=1, letra='*',
                     hojas_seleccionadas=None):
    """Devuelve (filas_validas, errores, avisos). No conecta con Access."""
    registros = []
    errores = []
    avisos = []
    repetidos = {}
    for archivo in archivos:
        nombre = Path(archivo).name
        try:
            seleccion = None
            if hojas_seleccionadas is not None:
                seleccion = set(hojas_seleccionadas.get(str(Path(archivo).resolve()), ()))
                if not seleccion:
                    continue
            hojas = (leer_libro(archivo) if seleccion is None else
                     leer_libro(archivo, hojas_elegidas=seleccion))
            nombres_vistos = set()
            cant_hojas = 0
            for nombre_hoja, filas in hojas:
                nombres_vistos.add(nombre_hoja)
                cant_hojas += 1
                if len(filas) < fila_encabezado:
                    errores.append('{} / {}: falta fila de encabezados'.format(nombre, nombre_hoja))
                    continue
                cab = [_txt(c).strip().lower() for c in filas[fila_encabezado - 1][:10]]
                if tuple(cab) != COLUMNAS:
                    errores.append('{} / {}: encabezados incorrectos. Esperado: {}'.format(
                        nombre, nombre_hoja, ', '.join(COLUMNAS)))
                    continue
                hallados = 0
                for numero, valores in enumerate(filas[fila_encabezado:], fila_encabezado + 1):
                    v = (list(valores) + [None] * 10)[:10]
                    if not any(_txt(x) for x in v):
                        continue
                    hallados += 1
                    try:
                        producto, modelo, tela, color_prenda = separar_producto(v[0])
                        talle = _txt(v[4]).upper()
                        if not re.fullmatch(r'[A-Z0-9]{1,3}', talle):
                            raise ValueError('talle invalido: {!r}'.format(v[4]))
                        rec = Estructura(
                            archivo=nombre, hoja=nombre_hoja, fila=numero,
                            cod_prod=_txt(v[0]), cod_producto=producto, cod_modelo=modelo,
                            cod_tela=tela, cod_talle=talle, cod_color=color_prenda, letra=letra,
                            cod_material=_cod(v[1], etiqueta='cod_material'),
                            cod_sub_material=_cod(v[2], etiqueta='cod_sub_material'),
                            color=_cod(v[3], etiqueta='color material'),
                            m2=_num(v[5], 'm2'), m=_num(v[6], 'm'),
                            cantidad=_num(v[7], 'cantidad'), moldes=_num(v[8], 'moldes'),
                            ancho_vtc=_num(v[9], 'ancho_vtc'))
                        key = rec.clave()
                        if key in repetidos:
                            previa = repetidos[key]
                            if rec.valores() != previa.valores():
                                errores.append('{}: clave duplicada con valores distintos a {}'.format(
                                    rec.ubicacion(), previa.ubicacion()))
                            else:
                                avisos.append('{}: duplicado identico de {} (se omite)'.format(
                                    rec.ubicacion(), previa.ubicacion()))
                            continue
                        repetidos[key] = rec
                        registros.append(rec)
                    except Exception as ex:
                        errores.append('{} / {} / fila {}: {}'.format(nombre, nombre_hoja, numero, ex))
                if not hallados:
                    avisos.append('{} / {}: sin registros'.format(nombre, nombre_hoja))
            if seleccion is not None and seleccion - nombres_vistos:
                errores.append('{}: las hojas seleccionadas ya no existen: {}'.format(
                    nombre, ', '.join(sorted(seleccion - nombres_vistos))))
            if not cant_hojas and seleccion is None:
                errores.append('{}: no hay hojas'.format(nombre))
        except Exception as ex:
            errores.append('{}: {}'.format(nombre, ex))
    return registros, errores, avisos
