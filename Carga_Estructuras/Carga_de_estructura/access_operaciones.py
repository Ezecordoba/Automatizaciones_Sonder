# -*- coding: utf-8 -*-
"""Operaciones SQL y lógica de simulación de las estructuras en la MDB principal.

Responsabilidades:
- Validar prendas y materiales contra el catálogo.
- Calcular kilos y desperdicio al planificar altas.
- Aplicar altas/bajas con transacciones y auditoría independiente.

La preparación del plan no ejecuta INSERT, UPDATE ni DELETE.
No se crean índices ni tablas en la MDB principal."""
from dataclasses import dataclass, replace
import hashlib
import json
from collections import OrderedDict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from time import perf_counter

from vinculaciones import normalizar_vinculaciones, grupo_registro, material_texto


@dataclass
class Operacion:
    """Resultado previsto para una fila Excel: acción, cantidades y datos de auditoría.

    Se calcula durante la simulación; la MDB principal solo se modifica en
    aplicar_operaciones()."""
    registro: object
    accion: str
    detalle: str = ''
    cantidad_final: Decimal = Decimal('0')
    total_cargado: Decimal = Decimal('0')
    precio: Decimal = Decimal('0')
    porcentaje_desperdicio: Decimal = Decimal('0')
    desperdicio: Decimal = Decimal('0')
    origen_desperdicio: str = ''
    completo_mat: int = 0
    advertencia: str = ''
    diferencias: tuple = ()
    valores_anteriores: tuple = ()
    clave_anterior: tuple = ()
    grupo_destino: tuple = ()  # Triple nuevo; agrupa talles sobrantes en vista previa
    # Protege el material destino cuando se solicita eliminar el origen coexistente.
    clave_destino: tuple = ()
    valores_destino: tuple = ()


def abrir_access(ruta, driver):
    """Abre una conexión ODBC transaccional con una MDB existente.

    No crea la MDB y deja autocommit desactivado para exigir commit explícito."""
    try:
        import pyodbc
    except ImportError:
        raise RuntimeError('Falta pyodbc. Instalar dependencias en Python 3.8 de 32 bits')
    path = Path(ruta)
    if not path.is_file():
        raise FileNotFoundError('No se encontro MDB: {}'.format(ruta))
    return pyodbc.connect('DRIVER={{{}}};DBQ={};'.format(driver, str(path)), autocommit=False)


def lista_diccionario(cursor):
    """Convierte el resultado completo de un cursor en diccionarios por columna.

    Los nombres de las columnas se normalizan a minúsculas."""
    campos = [c[0].lower() for c in cursor.description]
    return [dict(zip(campos, r)) for r in cursor.fetchall()]


def _d(v):
    """Convierte valores numéricos o nulos a Decimal; los nulos pasan a cero."""
    return Decimal(str(v or 0))


def _clave_mat(fila):
    """Clave completa del material dentro de una variante de prenda y talle.

    Se usa junto con _campos_prenda: material/submaterial/color/ancho_vtc.
    Distintos anchos pueden coexistir para un mismo material y talle.
    """
    return (str(fila['cod_material']).strip().upper().zfill(3),
            str(fila['cod_sub_material']).strip().upper().zfill(3),
            str(fila['color']).strip().upper().zfill(3),
            _d(fila.get('anchovtc')))


def _campos_prenda(r):
    """Extrae la clave de prenda en el orden requerido por los SQL parametrizados."""
    return (r.cod_producto, r.cod_modelo, r.cod_tela,
            r.cod_talle, r.cod_color, r.letra)


def _completo_material(r):
    """Calcula el código completo del material siguiendo la regla heredada de VB."""
    if r.cod_material == '001':
        return 1
    if r.cod_material == '022' and r.cod_sub_material == '001' and r.color == '000':
        return 2
    if r.cod_material == '022' and r.cod_sub_material > '001':
        return 8
    return 0


# Solo se comparan las magnitudes recibidas en el Excel. ancho_vtc es parte
# de la clave y nunca se considera una diferencia de valores numéricos.
TOLERANCIA = Decimal('0.0001')
CAMPOS_COMPARACION = ('m2', 'metrolineal', 'cantidad', 'cantmoldes')

# Metadatos derivados que también deben permanecer sin modificaciones entre
# Simular y Aplicar para validar la misma fotografía de la base de datos.
CAMPOS_OBSERVADOS = (
    'cantidad', 'm2', 'cantmoldes', 'metrolineal',
    'desperdicio', 'total_cargado', 'completo', 'anchovtc',
)


# -- CONSULTAS DE VALIDACIÓN: variantes, movimientos y materiales existentes --
def _prenda_estado(cursor, r):
    """Comprueba en PRENDAS si la variante no existe, está completa o es editable."""
    cursor.execute(
        """
            SELECT [completo]
            FROM [prendas]
            WHERE [cod_producto] = ?
                AND [cod_modelo] = ?
                AND [cod_tela] = ?
                AND [cod_talle] = ?
                AND [cod_color] = ?
                AND [letra] = ?
        """,
        _campos_prenda(r),
    )
    encontrados = cursor.fetchall()
    if not encontrados:
        return 'INEXISTENTE'
    if any(x[0] in (True, 1, -1) for x in encontrados):
        return 'COMPLETO'
    return 'EDITABLE'


def _mov_taller(cursor, r):
    """Detecta movimientos de taller asociados a la variante de prenda.

    El hallazgo genera una advertencia, no una baja automática."""
    cursor.execute(
        """
            SELECT TOP 1 [cod_producto]
            FROM [movi_taller]
            WHERE [cod_producto] = ?
                AND [cod_modelo] = ?
                AND [cod_tela] = ?
                AND [cod_talle] = ?
                AND [cod_color] = ?
                AND [letra] = ?
                AND [CORTE] < ?
        """,
        _campos_prenda(r) + (9999999,),
    )
    return cursor.fetchone() is not None


def precargar_movimientos(cursor, registros):
    """Consulta los talles con movimientos UNA vez por producto y letra.

    Evita repetir el recorrido de movi_taller por cada material o talle.
    La consulta es un SELECT DISTINCT y no crea índices ni tablas permanentes.
    Se utiliza tanto al simular como al revalidar cambios de códigos o bajas.
    """
    grupos = {}
    for r in registros:
        clave = (r.cod_producto, r.cod_modelo, r.cod_tela,
                 r.cod_color, r.letra)
        grupos.setdefault(clave, None)
    resultado = {}
    for clave in grupos:
        cursor.execute(
            """
            SELECT DISTINCT [cod_talle]
            FROM [movi_taller]
            WHERE [cod_producto] = ?
                AND [cod_modelo] = ?
                AND [cod_tela] = ?
                AND [cod_color] = ?
                AND [letra] = ?
                AND [CORTE] < ?
            """,
            clave + (9999999,),
        )
        resultado[clave] = {
            str(fila[0]).strip().upper() for fila in cursor.fetchall()
            if fila[0] is not None
        }
    return resultado


def _tiene_movimientos(cursor, registro, precargados=None):
    """Busca un talle en el caché; recurre a SQL individual si no hay caché."""
    if precargados is None:
        return _mov_taller(cursor, registro)
    clave = (registro.cod_producto, registro.cod_modelo, registro.cod_tela,
             registro.cod_color, registro.letra)
    return registro.cod_talle in precargados[clave]


def _existentes_de_prenda(cursor, r):
    """Agrupa los registros por clave exacta de material y ancho.

    Solo se consideran duplicados las filas que repiten toda la clave;
    distintos anchos son entradas independientes y válidas.
    """
    cursor.execute(
        """
        SELECT
            [cod_material], [cod_sub_material], [color], [anchovtc],
            [cantidad], [m2], [cantmoldes], [metrolineal],
            [desperdicio], [total_cargado], [completo]
        FROM [materiales_necesarios]
        WHERE [cod_producto] = ?
          AND [cod_modelo] = ?
          AND [cod_tela] = ?
          AND [cod_talle] = ?
          AND [cod_color] = ?
          AND [letra] = ?
        """,
        _campos_prenda(r),
    )
    existentes = {}
    for fila in lista_diccionario(cursor):
        existentes.setdefault(_clave_mat(fila), []).append(fila)
    return existentes


def _existe_registro(cursor, r):
    """Comprueba si la clave exacta, incluido ancho_vtc, ya existe."""
    cursor.execute(
        """
            SELECT TOP 1 [cod_material]
            FROM [materiales_necesarios]
            WHERE [cod_producto] = ?
                AND [cod_modelo] = ?
                AND [cod_tela] = ?
                AND [cod_talle] = ?
                AND [cod_color] = ?
                AND [letra] = ?
                AND [cod_material] = ?
                AND [cod_sub_material] = ?
                AND [color] = ?
                AND [anchovtc] = ?
        """,
        _campos_prenda(r) + (r.cod_material, r.cod_sub_material, r.color,
                              float(r.ancho_vtc)),
    )
    return cursor.fetchone() is not None


def _catalogo_submaterial(cursor, r):
    """Obtiene precio, ancho, rendimiento y marca insumo desde sub_material.

    Devuelve None si el material no figura en el catálogo."""
    cursor.execute(
        """
            SELECT
                [precio],
                [Ancho],
                [rinde],
                [insumo]
            FROM [sub_material]
            WHERE [cod_material] = ?
                AND [cod_sub_material] = ?
                AND [cod_color] = ?
        """,
        (r.cod_material, r.cod_sub_material, r.color),
    )
    fila = cursor.fetchone()
    if fila is None:
        return None
    return {'precio': _d(fila[0]), 'ancho': _d(fila[1]), 'rinde': _d(fila[2]),
            'insumo': fila[3] in (True, 1)}


# -- REGLAS DE DESPERDICIO: porcentaje general y excepción específica --
def _consultar_porcentaje_unico(cursor, sql, parametros, descripcion):
    """Evita aplicar un porcentaje arbitrario si el catalogo tiene conflictos.

    Una ausencia devuelve None (distinta de un porcentaje explicito de cero).
    Varias filas con el mismo porcentaje son equivalentes; porcentajes distintos
    bloquean la fila en la simulacion y no modifican Access.
    """
    cursor.execute(sql, parametros)
    encontrados = {_d(fila[0]) for fila in cursor.fetchall() if fila[0] is not None}
    if len(encontrados) > 1:
        raise ValueError('Porcentajes de desperdicio contradictorios en {}: {}'.format(
            descripcion, ', '.join(str(v) for v in sorted(encontrados))))
    return next(iter(encontrados)) if encontrados else None


def _porcentaje_desperdicio(cursor, r, insumo, generales, especificos):
    """Equivalente a dos UPDATE de VB, pero SOLO para el material que se inserta.

    Orden: teladesperdi general y luego teladesperdipmt (solo insumo=1).
    Nunca importa ni ejecuta codigo de Recalculo.
    """
    submaterial = r.cod_sub_material
    if submaterial not in generales:
        generales[submaterial] = _consultar_porcentaje_unico(
            cursor,
            """
                SELECT [porcentage]
                FROM [teladesperdi]
                WHERE [cod_tela] = ?
                """,
            (submaterial,), 'teladesperdi / {}'.format(submaterial))
    porcentaje = generales[submaterial]
    origen = 'teladesperdi' if porcentaje is not None else ''
    if insumo:
        clave = (r.cod_producto, r.cod_modelo, r.cod_tela, submaterial)
        if clave not in especificos:
            especificos[clave] = _consultar_porcentaje_unico(
                cursor,
                """
                    SELECT [porcentage]
                    FROM [teladesperdipmt]
                    WHERE [cod_prod] = ?
                        AND [cod_mod] = ?
                        AND [cod_tela] = ?
                        AND [tela] = ?
                    """,
                clave, 'teladesperdipmt / {}'.format(clave))
        if especificos[clave] is not None:
            porcentaje = especificos[clave]
            origen = 'teladesperdipmt'
    return (porcentaje if porcentaje is not None else Decimal('0'), origen)


# -- SIMULACIÓN: calcular decisiones sin escribir en la base de datos --
def _valores_propuestos(r, cantidad, total_cargado, desperdicio):
    """Campos de la estructura que el importador va a insertar o actualizar."""
    return {
        'cantidad': cantidad,
        'm2': r.m2,
        'cantmoldes': r.moldes,
        'metrolineal': r.m,
        'desperdicio': desperdicio,
        'total_cargado': total_cargado,
        'completo': _completo_material(r),
        'anchovtc': r.ancho_vtc,
    }


def _comparar_material(existente, propuesto):
    """Devuelve (campo, valor_actual, valor_nuevo) para diferencias significativas."""
    diferencias = []
    for campo in CAMPOS_COMPARACION:
        anterior = _d(existente.get(campo))
        nuevo = _d(propuesto[campo])
        # La tolerancia se aplica a magnitudes, no a los códigos de la clave.
        tolerancia = Decimal('0') if campo == 'completo' else TOLERANCIA
        if abs(anterior - nuevo) > tolerancia:
            diferencias.append((campo, anterior, nuevo))
    return tuple(diferencias)


def _valores_observados(fila):
    """Estado original exacto para detectar cambios posteriores a Simular."""
    return tuple((campo, str(_d(fila.get(campo)))) for campo in CAMPOS_OBSERVADOS)


def _filas_material_anterior(cursor, r, anterior):
    """Lee TODOS los talles de un material anterior para vincular por grupo.

    La consulta no depende de que el talle nuevo aparezca en el Excel.
    Por ello permite encontrar también talles sobrantes, por ejemplo T8.
    """
    cursor.execute(
        """
            SELECT
                [cod_talle], [cod_material], [cod_sub_material], [color],
                [anchovtc], [cantidad], [m2], [cantmoldes], [metrolineal],
                [desperdicio], [total_cargado], [completo]
            FROM [materiales_necesarios]
            WHERE [cod_producto] = ?
              AND [cod_modelo] = ?
              AND [cod_tela] = ?
              AND [cod_color] = ?
              AND [letra] = ?
              AND [cod_material] = ?
              AND [cod_sub_material] = ?
              AND [color] = ?
        """,
        (r.cod_producto, r.cod_modelo, r.cod_tela, r.cod_color,
         r.letra) + tuple(anterior),
    )
    return lista_diccionario(cursor)


def precargar_materiales(conexion, registros):
    """Lee UNA vez por producto los materiales comparables de todos sus talles.

    Evita consultar materiales_necesarios por cada talle y repetir la misma
    lectura para llenar el selector de material anterior. Solo hace SELECT;
    no agrega tablas, índices ni modifica la MDB.

    Clave del diccionario: producto/modelo/tela/color_prenda/letra.
    Resultado por producto: ``talles`` (índice por talle y clave del material)
    y ``filas`` (lista completa, necesaria para detectar sobrantes).
    """
    grupos = {}
    for r in registros:
        clave = (r.cod_producto, r.cod_modelo, r.cod_tela, r.cod_color, r.letra)
        grupos.setdefault(clave, r)
    cursor = conexion.cursor()
    resultado = {}
    for clave in grupos:
        cursor.execute(
            """
            SELECT
                [cod_talle], [cod_material], [cod_sub_material], [color],
                [anchovtc], [cantidad], [m2], [cantmoldes], [metrolineal],
                [desperdicio], [total_cargado], [completo]
            FROM [materiales_necesarios]
            WHERE [cod_producto] = ?
                AND [cod_modelo] = ?
                AND [cod_tela] = ?
                AND [cod_color] = ?
                AND [letra] = ?
            """,
            clave,
        )
        filas = lista_diccionario(cursor)
        talles = {}
        for fila in filas:
            talle = str(fila['cod_talle']).strip().upper()
            por_talle = talles.setdefault(talle, {})
            por_talle.setdefault(_clave_mat(fila), []).append(fila)
        resultado[clave] = {'talles': talles, 'filas': filas}
    return resultado


def consultar_materiales_para_vincular(conexion, registros, precargados=None):
    """Enumera grupos presentes en la base de datos, sin escribir ni cambiar estructuras.

    Es la lista de materiales anteriores seleccionables desde la vista previa.
    La búsqueda respeta producto/modelo/tela/color/letra y omite material 022.
    """
    cursor = conexion.cursor()
    productos = {}
    for r in registros:
        productos.setdefault((r.cod_producto, r.cod_modelo, r.cod_tela,
                              r.cod_color, r.letra), r)
    resultado = {}
    for clave, r in productos.items():
        if precargados is not None:
            grupos = {}
            for fila in precargados[clave]['filas']:
                triple = _clave_mat(fila)[:3]
                if triple[0] == '022':
                    continue
                grupos.setdefault(triple, set()).add(
                    str(fila['cod_talle']).strip().upper())
            resultado[''.join(clave[:4])] = [
                {'material': list(triple), 'talles': sorted(talles)}
                for triple, talles in sorted(grupos.items())
            ]
            continue
        cursor.execute(
            """
                SELECT [cod_material], [cod_sub_material], [color], [cod_talle]
                FROM [materiales_necesarios]
                WHERE [cod_producto] = ? AND [cod_modelo] = ?
                  AND [cod_tela] = ? AND [cod_color] = ? AND [letra] = ?
                  AND [cod_material] <> '022'
            """,
            clave,
        )
        grupos = {}
        for fila in cursor.fetchall():
            triple = tuple(str(fila[i]).strip().upper().zfill(3) for i in range(3))
            grupos.setdefault(triple, set()).add(str(fila[3]).strip().upper())
        resultado[''.join(clave[:4])] = [
            {'material': list(triple), 'talles': sorted(talles)}
            for triple, talles in sorted(grupos.items())
        ]
    return resultado


def _diferencias_codigo(anterior, r):
    """Diferencias de identificación, además de las cantidades comparadas."""
    return tuple((campo, viejo, nuevo) for campo, viejo, nuevo in zip(
        ('cod_material', 'cod_sub_material', 'color'), anterior,
        (r.cod_material, r.cod_sub_material, r.color)) if viejo != nuevo)


def _registro_sobrante(referencia, fila):
    """Representación informativa de un talle que no está en el Excel.

    Es una COPIA temporal de la fila de referencia, no altera archivos.
    """
    return replace(
        referencia,
        cod_talle=str(fila['cod_talle']).strip().upper(),
        cod_material=str(fila['cod_material']).strip().upper().zfill(3),
        cod_sub_material=str(fila['cod_sub_material']).strip().upper().zfill(3),
        color=str(fila['color']).strip().upper().zfill(3),
        ancho_vtc=_d(fila['anchovtc']),
        cantidad=_d(fila['cantidad']), m2=_d(fila['m2']),
        moldes=_d(fila['cantmoldes']), m=_d(fila['metrolineal']),
        archivo='ACCESS (registro anterior)', hoja='Solo en la base de datos', fila=0,
    )


def preparar_operaciones(conexion, registros, validar_movimientos=True,
                         log=lambda msg: None, decimales_kilos=5, vinculaciones=None,
                         materiales_precargados=None, movimientos_precargados=None):
    """Planifica ALTA, EXISTENTE o REEMPLAZAR, sin modificar ninguna MDB.

    Un registro existente igual (tolerancia 0,00001) se conserva. Si difiere,
    se informa campo a campo y queda pendiente de autorización del usuario.
    """
    if not isinstance(decimales_kilos, int) or not 4 <= decimales_kilos <= 8:
        raise ValueError('decimales_kilos debe estar entre 4 y 8')
    precision = Decimal('1').scaleb(-decimales_kilos)
    cursor = conexion.cursor()
    estados, existentes, catalogos = {}, {}, {}
    generales, especificos, movimiento = {}, {}, {}
    plan = []
    reemplazos_de_origen = set()
    vinculos = normalizar_vinculaciones(vinculaciones)
    grupos_excel = {}
    referencias = {}
    for registro in registros:
        clave = grupo_registro(registro)
        grupos_excel.setdefault(clave, []).append(registro)
        referencias.setdefault(clave, registro)
    sin_grupo = set(vinculos) - set(grupos_excel)
    if sin_grupo:
        raise ValueError('La vinculación no existe entre los materiales del Excel: {}'.format(
            ', '.join(str(x) for x in sorted(sin_grupo))))
    # Evita actualizar la fuente y a la vez procesarla como otro material del Excel.
    for vinculo in vinculos.values():
        grupo_origen = (vinculo['producto'],) + tuple(vinculo['anterior'])
        if grupo_origen in grupos_excel:
            raise ValueError('El material anterior {} también aparece en el Excel. '
                             'No se puede vincular y cargar ambas versiones simultáneamente.'.format(
                                 material_texto(vinculo['anterior'])))
    fuentes = {}
    for clave, vinculo in vinculos.items():
        referencia = referencias[clave]
        if materiales_precargados is not None:
            producto = (referencia.cod_producto, referencia.cod_modelo,
                        referencia.cod_tela, referencia.cod_color, referencia.letra)
            filas = [f for f in materiales_precargados[producto]['filas']
                     if _clave_mat(f)[:3] == tuple(vinculo['anterior'])]
        else:
            filas = _filas_material_anterior(cursor, referencia, vinculo['anterior'])
        if not filas:
            raise ValueError('No existe en la base de datos el material anterior {} del producto {}'.format(
                material_texto(vinculo['anterior']), vinculo['producto']))
        por_talle = {}
        for f in filas:
            por_talle.setdefault(str(f['cod_talle']).strip().upper(), []).append(f)
        fuentes[clave] = por_talle
    
    for r in registros:
        pk = _campos_prenda(r)
        if pk not in estados:
            estados[pk] = _prenda_estado(cursor, r)
            if estados[pk] == 'EDITABLE':
                if materiales_precargados is not None:
                    producto = (r.cod_producto, r.cod_modelo, r.cod_tela,
                                r.cod_color, r.letra)
                    existentes[pk] = materiales_precargados[producto]['talles'].get(
                        r.cod_talle, {})
                else:
                    existentes[pk] = _existentes_de_prenda(cursor, r)
                if validar_movimientos:
                    movimiento[pk] = _tiene_movimientos(
                        cursor, r, movimientos_precargados)
            log('Prenda {} {} {} {} {} {}: {}'.format(*pk, estados[pk]))

        if estados[pk] != 'EDITABLE':
            plan.append(Operacion(r, 'ERROR', 'Prenda {}'.format(estados[pk].lower())))
            continue
        advertencia = 'Tiene movimientos en el taller' if movimiento.get(pk) else ''
        if r.cod_material == '022':
            plan.append(Operacion(r, 'OMITIDO_022', 'Material 022 excluido de la carga',
                                  advertencia=advertencia))
            continue

        matkey = (r.cod_material, r.cod_sub_material, r.color)
        clave_reg = matkey + (r.ancho_vtc,)
        grupo = grupo_registro(r)
        vinculo = vinculos.get(grupo)
        anteriores = existentes[pk].get(clave_reg, [])
        clave_anterior = clave_reg
        fuente_coexistente = None
        if vinculo:
            # La vinculación es una decisión explícita entre tríos de códigos.
            # Dentro del talle, el destino solo existe si coincide TAMBIÉN
            # ancho_vtc. Otro ancho no impide dar de alta el nuevo registro.
            fuentes_talle = fuentes[grupo].get(r.cod_talle, [])
            fuentes_mismo_ancho = [f for f in fuentes_talle
                                  if _d(f['anchovtc']) == r.ancho_vtc]
            if len(fuentes_mismo_ancho) == 1:
                fuente_coexistente = fuentes_mismo_ancho[0]
            elif len(fuentes_talle) == 1:
                # Una sola fuente es inequívoca aun si cambia ancho en una
                # vinculación expresa. Nunca se elige entre dos al azar.
                fuente_coexistente = fuentes_talle[0]
            elif len(fuentes_talle) > 1:
                plan.append(Operacion(r, 'ERROR',
                    'Material anterior con varios anchos en este talle; '
                    'no se puede elegir cuál vincular automáticamente'))
                continue

            anteriores = existentes[pk].get(clave_reg, [])
            clave_anterior = clave_reg
            if not anteriores and fuente_coexistente:
                anteriores = [fuente_coexistente]
                clave_anterior = tuple(vinculo['anterior']) + (
                    _d(fuente_coexistente['anchovtc']),)
        # Sin vinculación, solo el registro de clave EXACTA es comparable.
        # Si cambia ancho_vtc, corresponde otra ALTA; nunca un REEMPLAZAR.
        if len(anteriores) > 1:
            plan.append(Operacion(r, 'ERROR',
                                  'Clave duplicada en la base de datos: revisar manualmente antes de cargar',
                                  advertencia=advertencia))
            continue

        if matkey not in catalogos:
            catalogos[matkey] = _catalogo_submaterial(cursor, r)
        cat = catalogos[matkey]
        if cat is None:
            plan.append(Operacion(r, 'ERROR', 'Submaterial no existe en catálogo',
                                  advertencia=advertencia))
            continue

        cantidad = r.cantidad
        total_cargado = Decimal('0')
        if r.cod_material == '001' and r.m2 > 0 and cantidad == 0:
            divisor = cat['ancho'] * cat['rinde']
            if divisor == 0:
                plan.append(Operacion(r, 'ERROR',
                                      'No se puede calcular kilos: Ancho o rinde = 0',
                                      advertencia=advertencia))
                continue
            cantidad = (r.m2 / divisor).quantize(precision, rounding=ROUND_HALF_EVEN)
            total_cargado = cantidad

        porcentaje, desperdicio, origen = Decimal('0'), Decimal('0'), ''
        if r.cod_material == '001':
            try:
                porcentaje, origen = _porcentaje_desperdicio(
                    cursor, r, cat['insumo'], generales, especificos)
            except ValueError as exc:
                plan.append(Operacion(r, 'ERROR', str(exc), advertencia=advertencia))
                continue
            desperdicio = cantidad * porcentaje / Decimal('100')
            if not origen:
                advertencia = '; '.join(x for x in (
                    advertencia, 'Textil sin regla de desperdicio: se utiliza 0') if x)

        propuesto = _valores_propuestos(r, cantidad, total_cargado, desperdicio)
        difs, valores_anteriores = (), ()
        destino_ya_existente = bool(vinculo and fuente_coexistente and
                                    anteriores and clave_anterior[:3] == matkey)
        if anteriores:
            # Solo una conversión real de códigos requiere prohibir movimientos;
            # comprobar un destino preexistente no cambia la identidad de su fila.
            cambia_codigos = bool(vinculo and clave_anterior[:3] != matkey)
            if cambia_codigos and pk not in movimiento:
                movimiento[pk] = _tiene_movimientos(
                    cursor, r, movimientos_precargados)
            if cambia_codigos and movimiento[pk]:
                plan.append(Operacion(r, 'ERROR',
                    'No se permite cambiar códigos: la prenda tiene movimientos de taller'))
                continue
            marcador = pk + clave_anterior
            if marcador in reemplazos_de_origen:
                plan.append(Operacion(r, 'ERROR',
                    'Dos filas Excel intentarían modificar un mismo material en la base de datos',
                    advertencia=advertencia))
                continue
            reemplazos_de_origen.add(marcador)
            difs = (_diferencias_codigo(vinculo['anterior'], r) if cambia_codigos else ()) + \
                   _comparar_material(anteriores[0], propuesto)
            valores_anteriores = _valores_observados(anteriores[0])
            accion = ('CAMBIO_CODIGOS' if cambia_codigos else
                      'REEMPLAZAR' if difs else 'EXISTENTE')
            detalle = ('; '.join('{}: {} -> {}'.format(*d) for d in difs)
                       if difs else 'Mismo material y valores dentro de tolerancia')
        else:
            accion = 'ALTA'
            detalle = 'Material nuevo en la estructura'

        if destino_ya_existente:
            nota = ('El material anterior {} también existe en este producto/talle. '
                    'Se conserva porque tiene una clave distinta.').format(
                        material_texto(vinculo['anterior']))
            advertencia = '; '.join(x for x in (advertencia, nota) if x)

        plan.append(Operacion(
            r, accion, detalle=detalle, cantidad_final=cantidad,
            total_cargado=total_cargado, precio=cat['precio'],
            porcentaje_desperdicio=porcentaje, desperdicio=desperdicio,
            origen_desperdicio=origen, completo_mat=_completo_material(r),
            advertencia=advertencia, diferencias=difs,
            valores_anteriores=valores_anteriores,
            clave_anterior=clave_anterior if anteriores else (),
            grupo_destino=matkey if vinculo else (),
        ))
        if destino_ya_existente:
            # La coexistencia se comunica como una fila propia del reporte:
            # jamás se elimina el origen como efecto secundario del REEMPLAZAR.
            origen = fuente_coexistente
            origen_registro = _registro_sobrante(r, origen)
            # El material de origen tiene una clave diferente del destino:
            # no se borra, incluso si el destino ya existe y requiere actualizar
            # alguno de los cuatro valores numéricos del Excel.
            accion_origen = 'ORIGEN_CONSERVADO'
            detalle_origen = (
                'El material anterior y el nuevo tienen claves distintas. '
                'El anterior se conserva sin modificaciones.'
            )
            plan.append(Operacion(
                origen_registro, accion_origen, detalle=detalle_origen,
                valores_anteriores=_valores_observados(origen),
                clave_anterior=tuple(vinculo['anterior']) + (_d(origen['anchovtc']),),
                clave_destino=clave_anterior,
                valores_destino=valores_anteriores,
                grupo_destino=matkey,
            ))

    # Los talles que existen solo en la base de datos no son bajas implícitas.
    # Se marcan como SOBRANTE, salvo selección explícita de BAJA_SOBRANTE.
    for grupo, vinculo in vinculos.items():
        referencia = referencias[grupo]
        talles_excel = {r.cod_talle for r in grupos_excel[grupo]}
        for talle, anteriores in sorted(fuentes[grupo].items()):
            if talle in talles_excel:
                continue
            # Un mismo material puede existir con varios anchos en el talle.
            # Cada ancho es una clave diferente, NO un duplicado.
            for anterior in anteriores:
                extra = _registro_sobrante(referencia, anterior)
                accion = 'BAJA_SOBRANTE' if vinculo['baja_sobrantes'] else 'SOBRANTE'
                detalle = ('Baja pedida expresamente del talle/ancho que solo existe en la base de datos'
                           if vinculo['baja_sobrantes'] else
                           'Este talle/ancho solo existe en la base de datos y se conservará sin cambios')
                if vinculo['baja_sobrantes']:
                    if _prenda_estado(cursor, extra) != 'EDITABLE':
                        accion, detalle = 'ERROR', ('No se permite dar de baja el talle {}: '
                                                  'prenda no editable').format(talle)
                    elif _tiene_movimientos(cursor, extra, movimientos_precargados):
                        accion, detalle = 'ERROR', ('No se permite baja del talle {}: '
                                                  'tiene movimientos de taller').format(talle)
                plan.append(Operacion(
                    extra, accion, detalle=detalle,
                    valores_anteriores=_valores_observados(anterior),
                    clave_anterior=tuple(vinculo['anterior']) + (_d(anterior['anchovtc']),),
                    grupo_destino=tuple(vinculo['nuevo']),
                ))
    return plan


def huella_plan(plan):
    """Firma estable del plan y valores observados en la base de datos al simular.

    Bloquea una aplicación basada en una vista previa desactualizada.
    """
    datos = []
    for op in plan:
        r = op.registro
        datos.append((r.clave(), r.archivo, r.hoja, r.fila,
                      str(r.m2), str(r.m), str(r.cantidad), str(r.moldes),
                      op.accion, str(op.cantidad_final),
                      str(op.total_cargado), str(op.desperdicio),
                      str(op.porcentaje_desperdicio), str(op.precio),
                      op.origen_desperdicio, op.valores_anteriores,
                      op.clave_anterior, op.grupo_destino, op.detalle,
                      op.clave_destino, op.valores_destino, op.advertencia,
                      tuple((a, str(b), str(c)) for a, b, c in op.diferencias)))
    texto = json.dumps(datos, ensure_ascii=False, default=str, separators=(',', ':'))
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()


def _insertar_material(cursor, op, usuario):
    """Inserta un material aprobado utilizando los valores calculados en la simulación.

    Se ejecuta únicamente durante Aplicar y dentro de la transacción principal."""
    r = op.registro
    sql = ("""
        INSERT INTO [materiales_necesarios] (
            [cod_producto],
            [cod_modelo],
            [cod_tela],
            [cod_talle],
            [cod_color],
            [letra],
            [cod_material],
            [cod_sub_material],
            [color],
            [cantidad],
            [ultimo_precio],
            [cod_usuario],
            [fecha_carga],
            [total_muestra],
            [total_cargado],
            [completo],
            [observaciones],
            [desperdicio],
            [m2],
            [cantmoldes],
            [metrolineal],
            [anchovtc],
            [AnchoUtil]
        )
        VALUES (
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?
        )
        """)
    cursor.execute(sql, (
        r.cod_producto, r.cod_modelo, r.cod_tela, r.cod_talle, r.cod_color, r.letra,
        r.cod_material, r.cod_sub_material, r.color, float(op.cantidad_final),
        float(op.precio), usuario, datetime.now(), 0.0, float(op.total_cargado),
        op.completo_mat, '', float(op.desperdicio), float(r.m2), float(r.moldes), float(r.m),
        float(r.ancho_vtc), 0.0))


def _reemplazar_material(cursor, op, usuario):
    """Actualiza SOLO una fila existente, autorizada y sin cambiar su clave.

    Se conservan precios, observaciones, total_muestra, ancho útil y otros
    metadatos no suministrados por el Excel. Esto evita borrar información
    ajena a la carga. No se ejecutan DELETE sobre registros existentes.
    """
    r = op.registro
    cursor.execute(
        """
        UPDATE [materiales_necesarios]
        SET [cantidad] = ?,
            [m2] = ?,
            [cantmoldes] = ?,
            [metrolineal] = ?,
            [desperdicio] = ?,
            [total_cargado] = ?,
            [anchovtc] = ?,
            [completo] = ?,
            [cod_usuario] = ?,
            [fecha_carga] = ?
        WHERE [cod_producto] = ?
          AND [cod_modelo] = ?
          AND [cod_tela] = ?
          AND [cod_talle] = ?
          AND [cod_color] = ?
          AND [letra] = ?
          AND [cod_material] = ?
          AND [cod_sub_material] = ?
          AND [color] = ?
          AND [anchovtc] = ?
        """,
        (
            float(op.cantidad_final), float(r.m2), float(r.moldes),
            float(r.m), float(op.desperdicio), float(op.total_cargado),
            float(r.ancho_vtc), op.completo_mat, usuario, datetime.now(),
        ) + _campos_prenda(r) + (
            r.cod_material, r.cod_sub_material, r.color,
            float(op.clave_anterior[3]),
        ),
    )
    if cursor.rowcount not in (1, -1):
        raise RuntimeError('UPDATE afectó {} filas; se esperaba 1'.format(cursor.rowcount))


def _cambiar_codigos_material(cursor, op, usuario):
    """Actualiza una fila por su CLAVE ANTERIOR; nunca busca por la nueva.

    Exige un único registro origen validado y ausencia del destino en la base de datos.
    """
    r = op.registro
    cursor.execute(
        """
            UPDATE [materiales_necesarios]
            SET [cod_material] = ?, [cod_sub_material] = ?, [color] = ?,
                [ultimo_precio] = ?, [cantidad] = ?, [m2] = ?, [cantmoldes] = ?,
                [metrolineal] = ?, [desperdicio] = ?, [total_cargado] = ?,
                [anchovtc] = ?, [completo] = ?,
                [cod_usuario] = ?, [fecha_carga] = ?
            WHERE [cod_producto] = ? AND [cod_modelo] = ?
              AND [cod_tela] = ? AND [cod_talle] = ?
              AND [cod_color] = ? AND [letra] = ?
              AND [cod_material] = ? AND [cod_sub_material] = ?
              AND [color] = ? AND [anchovtc] = ?
        """,
        (r.cod_material, r.cod_sub_material, r.color, float(op.precio),
         float(op.cantidad_final), float(r.m2), float(r.moldes),
         float(r.m), float(op.desperdicio), float(op.total_cargado),
         float(r.ancho_vtc), op.completo_mat, usuario, datetime.now()) +
        _campos_prenda(r) + tuple(op.clave_anterior[:3]) +
        (float(op.clave_anterior[3]),),
    )
    if cursor.rowcount not in (1, -1):
        raise RuntimeError('Cambio de códigos afectó {} filas; debía afectar 1'.format(cursor.rowcount))


def _eliminar_sobrante(cursor, op):
    """Baja individual SOLO de un talle sobrante solicitado expresamente."""
    r = op.registro
    cursor.execute(
        """
            DELETE FROM [materiales_necesarios]
            WHERE [cod_producto] = ? AND [cod_modelo] = ?
              AND [cod_tela] = ? AND [cod_talle] = ?
              AND [cod_color] = ? AND [letra] = ?
              AND [cod_material] = ? AND [cod_sub_material] = ?
              AND [color] = ? AND [anchovtc] = ?
        """,
        _campos_prenda(r) + tuple(op.clave_anterior[:3]) +
        (float(op.clave_anterior[3]),),
    )
    if cursor.rowcount not in (1, -1):
        raise RuntimeError('Baja de sobrante afectó {} filas; debía afectar 1'.format(cursor.rowcount))


def _clave_estructura(op):
    """Una estructura = producto-modelo-tela-color (todos los talles/letras)."""
    r = op.registro
    return (r.cod_producto, r.cod_modelo, r.cod_tela, r.cod_color)


def agrupar_cambios(plan):
    """Agrupa altas y bajas por producto/modelo/tela/color para aplicar cada lote."""
    grupos = OrderedDict()
    for op in plan:
        if op.accion in ('ALTA', 'REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR'):
            grupos.setdefault(_clave_estructura(op), []).append(op)
    return grupos


# -- SNAPSHOT Y CONCURRENCIA: estado previo y revalidación --
def _snapshot_estructura(cursor, clave):
    """Estado PREVIO de materiales_necesarios para todos los talles/letras.
    Devuelve todas las columnas necesarias para recuperar los registros luego.
    """
    cursor.execute(
        """
            SELECT
                [cod_producto],
                [cod_modelo],
                [cod_tela],
                [cod_talle],
                [cod_color],
                [letra],
                [cod_material],
                [cod_sub_material],
                [color],
                [cantidad],
                [ultimo_precio],
                [total_muestra],
                [total_cargado],
                [completo],
                [observaciones],
                [desperdicio],
                [m2],
                [AnchoUtil],
                [cantmoldes],
                [metrolineal],
                [anchovtc]
            FROM [materiales_necesarios]
            WHERE [cod_producto] = ?
                AND [cod_modelo] = ?
                AND [cod_tela] = ?
                AND [cod_color] = ?
        """,
        clave,
    )
    return lista_diccionario(cursor)


def _validar_plan_actual(cursor, operaciones, movimientos_precargados=None):
    """Revalida claves y contenido justo antes de escribir cada lote.

    Si hubo cambios después de simular, no se aplica un reemplazo basado en
    datos antiguos. La consulta y la escritura usan la misma transacción.
    """
    movimientos_verificados = {}
    estados_verificados = {}
    existentes_verificados = {}
    asteriscos_verificados = {}
    for op in operaciones:
        r = op.registro
        pk = _campos_prenda(r)
        if pk not in estados_verificados:
            estados_verificados[pk] = _prenda_estado(cursor, r)
        estado = estados_verificados[pk]
        if estado != 'EDITABLE':
            raise RuntimeError('{}: prenda {}'.format(r.ubicacion(), estado))
        if r.letra != '*' and pk not in asteriscos_verificados:
            cursor.execute(
                """
                SELECT TOP 1 [completo]
                FROM [prendas]
                WHERE [cod_producto] = ? AND [cod_modelo] = ?
                  AND [cod_tela] = ? AND [cod_talle] = ?
                  AND [cod_color] = ? AND [letra] = ? AND [completo] = 1
                """,
                (r.cod_producto, r.cod_modelo, r.cod_tela,
                 r.cod_talle, r.cod_color, '*'),
            )
            asteriscos_verificados[pk] = cursor.fetchone() is not None
        if asteriscos_verificados.get(pk, False):
            raise RuntimeError('La variante * está completa: {}'.format(r.ubicacion()))

        if op.accion in ('CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR'):
            clave_movimiento = _campos_prenda(r)
            if clave_movimiento not in movimientos_verificados:
                movimientos_verificados[clave_movimiento] = _tiene_movimientos(
                    cursor, r, movimientos_precargados)
            if movimientos_verificados[clave_movimiento]:
                raise RuntimeError('No se pueden cambiar códigos ni eliminar sobrantes '
                                   'con movimientos de taller: {}'.format(r.ubicacion()))
        # Una consulta SELECT por prenda y lote, aunque haya muchos materiales.
        if pk not in existentes_verificados:
            existentes_verificados[pk] = _existentes_de_prenda(cursor, r)
        existentes_prenda = existentes_verificados[pk]
        if op.accion == 'ALTA' and existentes_prenda.get(
                (r.cod_material, r.cod_sub_material, r.color, _d(r.ancho_vtc))):
            raise RuntimeError('El material apareció desde la simulación: {}'.format(r.ubicacion()))
        if op.accion in ('REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR'):
            actuales = existentes_prenda.get(op.clave_anterior, [])
            if op.accion == 'CAMBIO_CODIGOS' and existentes_prenda.get(
                    (r.cod_material, r.cod_sub_material, r.color, _d(r.ancho_vtc))):
                raise RuntimeError('La clave de destino ya está ocupada: {}'.format(r.ubicacion()))
            if len(actuales) != 1:
                raise RuntimeError('El material ya no existe o su clave exacta está duplicada: '
                                   '{}'.format(r.ubicacion()))
            if _valores_observados(actuales[0]) != op.valores_anteriores:
                raise RuntimeError('El material cambió desde la simulación: {}'.format(r.ubicacion()))
        if op.accion == 'BAJA_ANTERIOR':
            # La baja del origen SOLO es segura si el destino sigue presente
            # con los mismos datos observados al simular.
            destino = existentes_prenda.get(op.clave_destino, [])
            if len(destino) != 1 or _valores_observados(destino[0]) != op.valores_destino:
                raise RuntimeError('El material destino cambió o desapareció desde Simular: '
                                   '{}'.format(r.ubicacion()))


def aplicar_operaciones(conexion, auditoria, plan, usuario,
                        autorizar_reemplazos=False, log=lambda msg: None):
    """Aplica altas y reemplazos autorizados con auditoría previa por estructura.

    La respuesta negativa a reemplazar no aborta las altas. En su lugar se
    omiten TODAS las acciones REEMPLAZAR, se registran como omitidas en el
    reporte final y solo se insertan los materiales nuevos.

    Se mantiene el protocolo PREPARADO -> COMMIT principal -> APLICADO, con
    gestión de errores inciertos (REVISION) al haber dos MDB independientes.
    """
    from auditoria_mdb import comprobar_pendientes, registrar_lote, cambiar_estado

    if any(op.accion == 'BAJA_ANTERIOR' for op in plan):
        raise RuntimeError(
            'La baja del material anterior por coexistencia ya no está habilitada. '
            'Volvé a Simular / Validar para generar el plan actualizado.')
    if any(op.accion == 'ERROR' for op in plan):
        raise RuntimeError('Hay filas con ERROR: se bloqueó toda la importación')
    comprobar_pendientes(auditoria)

    elegidas = [op for op in plan if op.accion == 'ALTA' or
                (op.accion in ('REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR') and autorizar_reemplazos)]
    grupos = agrupar_cambios(elegidas)
    ids_elegidos = {id(op) for op in elegidas}
    resultados = [(op, 'OMITIDO' if op.accion in ('REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR') else 'SIN_CAMBIOS')
                  for op in plan if id(op) not in ids_elegidos]
    cursor = conexion.cursor()
    aplicados = 0
    for numero, (clave, operaciones) in enumerate(grupos.items(), 1):
        lote_id = None
        principal_confirmada = False
        commit_intentado = False
        try:
            inicio_lote = perf_counter()
            movimientos_lote = None
            if any(op.accion in ('CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR')
                   for op in operaciones):
                movimientos_lote = precargar_movimientos(cursor, (
                    op.registro for op in operaciones
                    if op.accion in ('CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR')))
            _validar_plan_actual(cursor, operaciones,
                                 movimientos_precargados=movimientos_lote)
            tiempo_validacion = perf_counter() - inicio_lote
            snapshot = _snapshot_estructura(cursor, clave)
            tiempo_snapshot = perf_counter() - inicio_lote - tiempo_validacion
            lote_id = registrar_lote(auditoria, clave, usuario, operaciones, snapshot)
            tiempo_auditoria = perf_counter() - inicio_lote - tiempo_validacion - tiempo_snapshot
            log('Lote {} preparado: {}-{}-{}-{}, {} operaciones'.format(
                lote_id, *clave, len(operaciones)))
            inicio_escritura = perf_counter()
            for op in operaciones:
                if op.accion == 'ALTA':
                    _insertar_material(cursor, op, usuario)
                elif op.accion == 'REEMPLAZAR':
                    _reemplazar_material(cursor, op, usuario)
                elif op.accion == 'CAMBIO_CODIGOS':
                    _cambiar_codigos_material(cursor, op, usuario)
                elif op.accion in ('BAJA_SOBRANTE', 'BAJA_ANTERIOR'):
                    _eliminar_sobrante(cursor, op)
                else:
                    raise RuntimeError('Acción no implementada: {}'.format(op.accion))
            commit_intentado = True
            conexion.commit()
            principal_confirmada = True
            cambiar_estado(auditoria, lote_id, 'APLICADO',
                           '{} operaciones aplicadas'.format(len(operaciones)))
            aplicados += len(operaciones)
            resultados.extend((op, 'APLICADO') for op in operaciones)
            log('Lote {}/{} id {} APLICADO: {} operaciones'.format(
                numero, len(grupos), lote_id, len(operaciones)))
            log('TIEMPOS lote {}: validar {:.2f}s; snapshot {:.2f}s; '
                'auditoría inicial {:.2f}s; escritura y commit {:.2f}s'.format(
                    lote_id, tiempo_validacion, tiempo_snapshot,
                    tiempo_auditoria, perf_counter() - inicio_escritura))
        except Exception as exc:
            if not principal_confirmada and not commit_intentado:
                try:
                    conexion.rollback()
                    if lote_id is not None:
                        cambiar_estado(auditoria, lote_id, 'CANCELADO',
                                       'Se revirtió MDB principal: {}'.format(str(exc)))
                except Exception as fallo:
                    log('ATENCIÓN: no se pudo cancelar auditoría: {}'.format(fallo))
            else:
                try:
                    conexion.rollback()
                except Exception:
                    pass
                if lote_id is not None:
                    try:
                        cambiar_estado(auditoria, lote_id, 'REVISION',
                                       'Commit principal confirmado o incierto: {}'.format(exc))
                    except Exception as fallo:
                        log('Lote {} queda PREPARADO (revisar): {}'.format(lote_id, fallo))
            log('ERROR lote {}-{}-{}-{} id {}: {}'.format(*clave, lote_id, exc))
            raise RuntimeError('Importación detenida en lote {}. {} operaciones de '
                               'estructuras anteriores quedaron confirmadas. '
                               'Consultar MDB de auditoría antes de reintentar: {}'.format(
                                   lote_id, aplicados, exc)) from exc
    return resultados
