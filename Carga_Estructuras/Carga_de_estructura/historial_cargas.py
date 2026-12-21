# -*- coding: utf-8 -*-
"""Informes de carga legibles para el usuario final del Importador Sonder.

Se genera un TXT permanente por cada aplicación finalizada. Los movimientos se
obtienen EXCLUSIVAMENTE de los resultados de escritura, nunca de la simulación.
El JSON de control de hojas procesadas se mantiene independiente.
"""

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


NOMBRES_ACCIONES = {
    'ALTA': 'Alta de material',
    'REEMPLAZAR': 'Actualización de valores',
    'CAMBIO_CODIGOS': 'Cambio de códigos',
    'BAJA_SOBRANTE': 'Baja de talle sobrante',
    'BAJA_ANTERIOR': 'Baja del material anterior',
    'EXISTENTE': 'Sin cambios',
    'SOBRANTE': 'Talle sobrante conservado',
    'ORIGEN_CONSERVADO': 'Material anterior conservado',
    'ERROR': 'Registro con error',
}

# Nombres habituales de los campos, sin modificar sus valores originales.
NOMBRES_CAMPOS = {
    'm2': 'Superficie (m²)',
    'superficie': 'Superficie (m²)',
    'm': 'Metros lineales (m)',
    'metros': 'Metros lineales (m)',
    'metrolineal': 'Metros lineales (m)',
    'cantidad': 'Cantidad',
    'cantmoldes': 'Moldes',
    'moldes': 'Moldes',
    'cod_material': 'Material',
    'cod_sub_material': 'Submaterial',
    'color': 'Color del material',
    'ancho_vtc': 'Ancho VTC',
}

ACCIONES_CAMBIO = ('ALTA', 'REEMPLAZAR', 'CAMBIO_CODIGOS',
                   'BAJA_SOBRANTE', 'BAJA_ANTERIOR')
ORIGENES_SINTETICOS = {'ACCESS (REGISTRO ANTERIOR)',
                       'BASE DE DATOS (REGISTRO ANTERIOR)'}
ANCHO_LINEA = 76


def _valor(valor, numerico=False):
    """Presentación decimal local. No convierte identificadores alfanuméricos."""
    texto = str(valor)
    return texto.replace('.', ',') if numerico else texto


def _nombre_archivo(ruta):
    """Nombre de libro compatible con rutas Windows y otras plataformas."""
    return str(ruta).replace('\\', '/').rsplit('/', 1)[-1]


def _clave_grupo(registro, grupo):
    # La variante de prenda y los campos del material deben mantenerse separados.
    return (''.join((registro.cod_producto, registro.cod_modelo,
                     registro.cod_tela, registro.cod_color)), *tuple(grupo))


def _nombre_producto(registro):
    return str(registro.cod_prod)


def _identificacion(op):
    r = op.registro
    texto = ('Talle {}  |  Material {} / {} / {}  |  Ancho VTC {}').format(
        r.cod_talle, r.cod_material, r.cod_sub_material, r.color,
        _valor(r.ancho_vtc, numerico=True))
    if getattr(r, 'letra', '') not in ('', '*', None):
        texto += '  |  Variante {}'.format(r.letra)
    return texto


def _descripcion_cambio(op):
    """Lista de las diferencias visibles; los códigos ya se muestran aparte."""
    cambios = []
    for campo, antes, despues in getattr(op, 'diferencias', ()):
        if op.accion == 'CAMBIO_CODIGOS' and campo in (
                'cod_material', 'cod_sub_material', 'color'):
            continue
        nombre = NOMBRES_CAMPOS.get(str(campo).lower(), str(campo))
        numerico = str(campo).lower() in (
            'm2', 'superficie', 'm', 'metros', 'metrolineal',
            'cantidad', 'cantmoldes', 'moldes', 'ancho_vtc')
        cambios.append('      {}: {}  →  {}'.format(
            nombre, _valor(antes, numerico), _valor(despues, numerico)))
    return cambios


def _detalle_aplicado(op):
    lineas = ['    • {}'.format(_identificacion(op))]
    if op.accion == 'ALTA':
        r = op.registro
        lineas.append('      Valores del archivo: Cantidad {}  |  Superficie {} m²  |  '
                      'Metros {} m  |  Moldes {}'.format(
                          _valor(r.cantidad, True), _valor(r.m2, True),
                          _valor(r.m, True), _valor(r.moldes, True)))
        cantidad_final = getattr(op, 'cantidad_final', None)
        if cantidad_final is not None and cantidad_final != r.cantidad:
            lineas.append('      Cantidad finalmente cargada: {}'.format(
                _valor(cantidad_final, True)))
    elif op.accion == 'CAMBIO_CODIGOS' and getattr(op, 'clave_anterior', ()):
        anterior = op.clave_anterior
        lineas.append('      Material anterior: {} / {} / {}  |  Ancho VTC {}'.format(
            *anterior[:3], _valor(anterior[3], True)))
        lineas.append('      Material nuevo:    {} / {} / {}'.format(
            op.registro.cod_material, op.registro.cod_sub_material, op.registro.color))
    lineas.extend(_descripcion_cambio(op))
    if (op.accion in ('CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR')
            and not getattr(op, 'diferencias', None)
            and getattr(op, 'detalle', '')):
        lineas.append('      {}'.format(op.detalle))
    return lineas


def _resumen(estados, operaciones):
    aplicadas = Counter(op.accion for op in operaciones
                        if estados.get(id(op)) == 'APLICADO')
    sin_cambios = sum(1 for op in operaciones if op.accion == 'EXISTENTE'
                      and estados.get(id(op)) == 'SIN_CAMBIOS')
    omitidas = sum(1 for op in operaciones if estados.get(id(op)) == 'OMITIDO')
    conservadas = sum(1 for op in operaciones if op.accion in
                      ('ORIGEN_CONSERVADO', 'SOBRANTE'))
    return aplicadas, sin_cambios, omitidas, conservadas


def _linea_resumen(aplicadas, sin_cambios, omitidas):
    """Resumen breve de la hoja en dos líneas, para evitar texto cortado."""
    altas = aplicadas['ALTA']
    actualizaciones = aplicadas['REEMPLAZAR']
    codigos = aplicadas['CAMBIO_CODIGOS']
    bajas = aplicadas['BAJA_SOBRANTE'] + aplicadas['BAJA_ANTERIOR']
    return [
        '  {} agregado{}  |  {} {}  |  {} cambio{} de código  |  {} baja{}'.format(
            altas, '' if altas == 1 else 's',
            actualizaciones, 'actualización' if actualizaciones == 1 else 'actualizaciones',
            codigos, '' if codigos == 1 else 's',
            bajas, '' if bajas == 1 else 's'),
        '  Sin cambios: {}  |  No aplicados: {}'.format(sin_cambios, omitidas),
    ]


def _separar_por_hoja(plan):
    """Agrupa movimientos por archivo/hoja sin atribuir bajas ambiguas."""
    grupos = defaultdict(set)
    por_archivo_hoja = defaultdict(list)
    sin_origen = []
    for op in plan:
        r = op.registro
        if str(r.archivo).upper() in ORIGENES_SINTETICOS or r.fila == 0:
            continue
        clave = (_nombre_archivo(r.archivo).casefold(), r.hoja)
        por_archivo_hoja[clave].append(op)
        grupo = (r.cod_material, r.cod_sub_material, r.color)
        grupos[_clave_grupo(r, grupo)].add(clave)

    for op in plan:
        r = op.registro
        if str(r.archivo).upper() not in ORIGENES_SINTETICOS and r.fila != 0:
            continue
        destino = tuple(getattr(op, 'grupo_destino', ()) or ())
        candidatos = (grupos.get(_clave_grupo(r, destino), set())
                      if len(destino) == 3 else set())
        if len(candidatos) == 1:
            por_archivo_hoja[next(iter(candidatos))].append(op)
        else:
            sin_origen.append(op)
    return por_archivo_hoja, sin_origen


def texto_historial(plan, resultados, archivos, hojas_seleccionadas=None,
                    reporte_csv='', archivos_movidos=(), fecha=None):
    """Devuelve un informe TXT claro, con operaciones efectivamente aplicadas."""
    fecha = fecha or datetime.now()
    estados = {id(op): estado for op, estado in resultados}
    rutas = {_nombre_archivo(a).casefold(): Path(a) for a in archivos}
    por_archivo_hoja, sin_origen = _separar_por_hoja(plan)
    movidos = {str(Path(a).resolve()).casefold(): str(b)
               for a, b in archivos_movidos}

    # Contabilizar las hojas realmente incluidas, incluso si no hubo modificaciones.
    secciones = []
    operaciones_contadas = []
    for nombre, archivo in rutas.items():
        seleccion = None
        if hojas_seleccionadas is not None:
            seleccion = hojas_seleccionadas.get(str(archivo.resolve()))
            if seleccion is None:
                seleccion = hojas_seleccionadas.get(str(archivo))
        hojas = list(seleccion or ()) if seleccion is not None else []
        hojas = list(dict.fromkeys(
            hojas + [hoja for nombre2, hoja in por_archivo_hoja if nombre2 == nombre]))
        paginas = []
        for hoja in hojas:
            ops = list(por_archivo_hoja.get((nombre, hoja), ()))
            operaciones_contadas.extend(ops)
            paginas.append((hoja, ops))
        secciones.append((archivo, paginas))
    operaciones_contadas.extend(sin_origen)

    total_aplicadas, total_iguales, total_omitidas, total_conservadas = _resumen(
        estados, operaciones_contadas)
    total_hojas = sum(len(hojas) for _, hojas in secciones)
    total_bajas = total_aplicadas['BAJA_SOBRANTE'] + total_aplicadas['BAJA_ANTERIOR']
    contadores = (
        ('Archivos incluidos', len(secciones)),
        ('Hojas incluidas', total_hojas),
        ('Registros nuevos agregados', total_aplicadas['ALTA']),
        ('Registros con valores actualizados', total_aplicadas['REEMPLAZAR']),
        ('Cambios de código realizados', total_aplicadas['CAMBIO_CODIGOS']),
        ('Registros dados de baja', total_bajas),
        ('Registros que ya coincidían', total_iguales),
        ('Operaciones no aplicadas', total_omitidas),
    )
    linea = '─' * ANCHO_LINEA
    doble = '═' * ANCHO_LINEA
    lineas = [
        'SONDER',
        'INFORME DE CARGA DE ESTRUCTURAS',
        doble,
        'Fecha: {}'.format(fecha.strftime('%d/%m/%Y - %H:%M:%S')),
        'Estado: carga finalizada (no es una simulación)',
        '',
        'RESUMEN GENERAL',
        linea,
    ]
    lineas.extend('  {:<38}{}'.format(nombre + ':', valor)
                  for nombre, valor in contadores)
    lineas.extend(['', 'DETALLE POR ARCHIVO Y HOJA', doble])
    for i, (archivo, paginas) in enumerate(secciones, 1):
        destino = movidos.get(str(archivo.resolve()).casefold())
        lineas.extend([
            '',
            'ARCHIVO {} DE {}: {}'.format(i, len(secciones), _nombre_archivo(archivo)),
            linea,
            ('  Estado del archivo: Movido a Procesados' if destino
             else '  Estado del archivo: Permanece en la carpeta de origen'),
            '  Ruta original: {}'.format(archivo),
        ])
        if destino:
            lineas.append('  Ubicación final: {}'.format(destino))
        if not paginas:
            lineas.append('  No se identificaron hojas con operaciones en este archivo.')
        for hoja, ops in paginas:
            aplicadas, iguales, omitidas, conservadas = _resumen(estados, ops)
            lineas.extend([
                '',
                '  HOJA: {}'.format(hoja),
                '  {}'.format('─' * 66),
            ])
            lineas.extend(_linea_resumen(aplicadas, iguales, omitidas))
            titulos = (
                ('ALTA', 'MATERIALES AGREGADOS'),
                ('REEMPLAZAR', 'VALORES ACTUALIZADOS'),
                ('CAMBIO_CODIGOS', 'CAMBIOS DE CÓDIGO'),
                ('BAJA_SOBRANTE', 'BAJAS DE TALLES SOBRANTES'),
                ('BAJA_ANTERIOR', 'BAJAS DE MATERIALES ANTERIORES'),
            )
            for accion, titulo in titulos:
                hechos = [op for op in ops if op.accion == accion and
                          estados.get(id(op)) == 'APLICADO']
                if not hechos:
                    continue
                lineas.extend(['', '  {} ({})'.format(titulo, len(hechos))])
                for op in hechos:
                    lineas.extend(_detalle_aplicado(op))

            if iguales:
                lineas.append('')
                lineas.append('  SIN CAMBIOS: {} {} {} con la base de datos.'.format(
                    iguales, 'registro' if iguales == 1 else 'registros',
                    'ya coincidía' if iguales == 1 else 'ya coincidían'))
            if conservadas:
                lineas.append('  CONSERVADOS: {} {} {} sin modificar.'.format(
                    conservadas, 'registro' if conservadas == 1 else 'registros',
                    'existente' if conservadas == 1 else 'existentes'))
            saltadas = [op for op in ops if estados.get(id(op)) == 'OMITIDO']
            if saltadas:
                lineas.extend(['', '  NO APLICADOS ({}):'.format(len(saltadas))])
                for op in saltadas:
                    lineas.append('    • {} — {}'.format(
                        NOMBRES_ACCIONES.get(op.accion, op.accion), _identificacion(op)))
            if not ops:
                lineas.append('  No hubo operaciones en esta hoja.')
            if ops and not (sum(aplicadas.values()) or iguales or omitidas or conservadas):
                lineas.append('  No se realizaron modificaciones en esta hoja.')

    if sin_origen:
        lineas.extend([
            '', doble,
            'OPERACIONES SIN HOJA DE ORIGEN IDENTIFICABLE',
            'No se asignan a un Excel cuando la procedencia no es inequívoca.',
            linea,
        ])
        for op in sin_origen:
            estado = estados.get(id(op), 'NO MODIFICADO')
            lineas.append('  {} — {} — {}'.format(
                NOMBRES_ACCIONES.get(op.accion, op.accion), estado,
                _identificacion(op)))

    lineas.extend([
        '', doble,
        'INFORMACIÓN ADICIONAL',
        '  El ancho VTC identifica el registro; no es una diferencia numérica.',
        '  Valores comparados: superficie (m²), metros lineales, cantidad y moldes.',
        '  Solo figuran como realizadas las operaciones confirmadas en la base.',
        ('  Reporte técnico CSV: {}'.format(reporte_csv)
         if reporte_csv else '  Reporte técnico CSV: no disponible'),
        doble, '',
    ])
    return '\n'.join(lineas)


def guardar_historial(carpeta_origen, plan, resultados, archivos,
                      hojas_seleccionadas=None, reporte_csv='',
                      archivos_movidos=(), fecha=None):
    """Guarda un TXT por ejecución en ORIGEN.carpeta_control, sin sobrescribir."""
    from gestion_hojas import ruta_avance
    destino = ruta_avance(carpeta_origen).parent
    destino.mkdir(parents=True, exist_ok=True)
    fecha = fecha or datetime.now()
    contenido = texto_historial(plan, resultados, archivos,
                                hojas_seleccionadas=hojas_seleccionadas,
                                reporte_csv=reporte_csv,
                                archivos_movidos=archivos_movidos, fecha=fecha)
    base = 'Historial_Carga_{}'.format(fecha.strftime('%Y%m%d_%H%M%S_%f'))
    for n in range(1000):
        sufijo = '' if n == 0 else '_{}'.format(n)
        salida = destino / (base + sufijo + '.txt')
        try:
            with salida.open('x', encoding='utf-8-sig') as archivo:
                archivo.write(contenido)
            return salida
        except FileExistsError:
            continue
    raise RuntimeError('No se pudo encontrar un nombre de historial libre en {}'.format(destino))
