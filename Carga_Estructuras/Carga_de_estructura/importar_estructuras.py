# -*- coding: utf-8 -*-
"""Punto central de ejecución del importador de estructuras Sonder.

Flujo: descubrir planillas -> validar -> construir plan -> generar reporte ->
(opcional) asegurar auditoría y aplicar en Access. Simular es de solo lectura
sobre las MDB. Recálculo se ejecuta por separado antes de importar."""
import argparse
import configparser
import csv
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from time import perf_counter

from lector_estructuras import leer_estructuras
from origen_carpeta import listar_planillas


def directorio_app():
    """Devuelve la carpeta del script o del ejecutable distribuido con PyInstaller."""
    return Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent


def ruta_config():
    """Obtiene la ruta del configuracion.ini junto al programa."""
    return directorio_app() / 'configuracion.ini'


def leer_config():
    """Carga configuracion.ini sin interpolar caracteres de las rutas de Windows."""
    p = ruta_config()
    if not p.is_file():
        raise RuntimeError('No existe configuracion.ini junto a la aplicacion: {}'.format(p))
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(str(p), encoding='utf-8-sig')
    return cfg


def resolver_ruta(ruta):
    """Expande variables, resuelve rutas relativas contra la carpeta del programa."""
    if not ruta.strip():
        return ''
    p = Path(os.path.expandvars(os.path.expanduser(ruta.strip())))
    return str(p if p.is_absolute() else directorio_app() / p)


COLUMNAS_REPORTE = (
    'archivo', 'hoja', 'fila', 'cod_prod', 'cod_talle', 'cod_material',
    'cod_sub_material', 'color', 'ancho_vtc', 'm2', 'm', 'cantidad_excel',
    'cantidad_final', 'porcentaje_desperdicio', 'desperdicio',
    'origen_desperdicio', 'moldes', 'accion', 'campos_diferentes',
    'datos_actuales', 'datos_propuestos', 'resultado_aplicacion',
    'detalle', 'advertencia', 'material_anterior', 'talle_anterior',
    'ancho_anterior', 'grupo_destino',
)


def crear_reporte(registros, errores, avisos, plan=None, resultados=None):
    """Crea CSV de simulación/aplicación que incluye diferencias campo a campo.

    El archivo es UTF-8 BOM y usa punto y coma. Nunca modifica los Excel/ODS.
    """
    # Se usa la carpeta del INI o, si no se configuro, reportes junto al EXE.
    from inicializacion_carpetas import carpeta_de_salida
    directorio = carpeta_de_salida(leer_config(), 'carpeta_reportes', 'reportes')
    directorio.mkdir(exist_ok=True, parents=True)
    ruta = directorio / 'estructura_{}.csv'.format(datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    estados = {id(op): estado for op, estado in (resultados or [])}
    with ruta.open('w', newline='', encoding='utf-8-sig') as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS_REPORTE, delimiter=';')
        escritor.writeheader()
        if plan is not None:
            for op in plan:
                r = op.registro
                cambios = list(op.diferencias)
                anterior = op.clave_anterior
                grupo_destino = op.grupo_destino or (
                    r.cod_material, r.cod_sub_material, r.color)
                escritor.writerow({
                    'material_anterior': ' / '.join(str(v) for v in anterior[:3]) if anterior else '',
                    'talle_anterior': r.cod_talle if anterior else '',
                    'ancho_anterior': str(anterior[3]) if anterior else '',
                    'grupo_destino': ' / '.join(grupo_destino),
                    'archivo': r.archivo, 'hoja': r.hoja, 'fila': r.fila,
                    'cod_prod': r.cod_prod, 'cod_talle': r.cod_talle,
                    'cod_material': r.cod_material, 'cod_sub_material': r.cod_sub_material,
                    'color': r.color, 'ancho_vtc': r.ancho_vtc, 'm2': r.m2,
                    'm': r.m, 'cantidad_excel': r.cantidad,
                    'cantidad_final': op.cantidad_final,
                    'porcentaje_desperdicio': op.porcentaje_desperdicio if r.cod_material == '001' else '',
                    'desperdicio': op.desperdicio if r.cod_material == '001' else '',
                    'origen_desperdicio': op.origen_desperdicio,
                    'moldes': r.moldes, 'accion': op.accion,
                    'campos_diferentes': ', '.join(campo for campo, _, _ in cambios),
                    'datos_actuales': ' | '.join('{}={}'.format(campo, actual)
                                                for campo, actual, _ in cambios),
                    'datos_propuestos': ' | '.join('{}={}'.format(campo, nuevo)
                                                  for campo, _, nuevo in cambios),
                    'resultado_aplicacion': estados.get(id(op), 'PENDIENTE' if op.accion in ('ALTA', 'REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE') else 'SIN_CAMBIOS'),
                    'detalle': op.detalle, 'advertencia': op.advertencia,
                })
        else:
            for r in registros:
                escritor.writerow({
                    'archivo': r.archivo, 'hoja': r.hoja, 'fila': r.fila,
                    'cod_prod': r.cod_prod, 'cod_talle': r.cod_talle,
                    'cod_material': r.cod_material, 'cod_sub_material': r.cod_sub_material,
                    'color': r.color, 'ancho_vtc': r.ancho_vtc, 'm2': r.m2,
                    'm': r.m, 'cantidad_excel': r.cantidad,
                    'moldes': r.moldes, 'accion': 'VALIDO_EXCEL',
                    'detalle': 'Sin consultar la base de datos',
                })
        for accion, mensajes in (('ERROR_EXCEL', errores), ('AVISO', avisos)):
            for mensaje in mensajes:
                escritor.writerow({'accion': accion, 'detalle': mensaje})
    return ruta


def ejecutar(origen='carpeta', archivos=None, aplicar=False,
            autorizar_reemplazos=False, huella_esperada=None,
            solo_excel=False, log=print, carpeta=None, vinculaciones=None,
            registros_cache=None, hojas_seleccionadas=None):
    """Simula o aplica la carga en un único modo de comparación de materiales.

    Al aplicar exige la firma del plan mostrado al usuario. Se vuelve a leer
    la base de datos antes de escribir y se cancela si el plan ya no coincide.
    """
    # Preparar todas las carpetas antes de leer Excel o iniciar una escritura.
    # La MDB principal nunca se crea automaticamente.
    from inicializacion_carpetas import inicializar_carpetas
    cfg = leer_config()
    rutas = inicializar_carpetas(cfg)
    log_original = log
    carpeta_logs = rutas['logs']
    ruta_log = carpeta_logs / 'importacion_{}.log'.format(
        datetime.now().strftime('%Y%m%d_%H%M%S_%f'))

    def log(mensaje):
        with ruta_log.open('a', encoding='utf-8') as salida:
            salida.write(str(mensaje) + '\n')
        log_original(mensaje)

    log('Log de ejecución: {}'.format(ruta_log))
    if origen not in ('local', 'carpeta'):
        raise ValueError('Origen inválido: carpeta o local')
    if aplicar and solo_excel:
        raise ValueError('No se puede aplicar con --solo-excel')
    if aplicar and not huella_esperada:
        raise RuntimeError('Se requiere una simulación previa y su huella para aplicar')

    if origen == 'carpeta':
        ruta_origen = resolver_ruta(carpeta if carpeta is not None else
                                   cfg.get('ORIGEN', 'carpeta', fallback=''))
        incluir = cfg.getboolean('ORIGEN', 'incluir_subcarpetas', fallback=False)
        log('Leyendo carpeta de estructuras (solo lectura): {}'.format(ruta_origen))
        archivos = listar_planillas(ruta_origen, incluir_subcarpetas=incluir)
    else:
        archivos = [Path(archivo) for archivo in (archivos or [])]
    # El panel puede entregar únicamente las hojas elegidas, incluso dentro de un
    # mismo libro. La búsqueda y validación de las demás hojas se omiten.
    if hojas_seleccionadas is not None:
        hojas_seleccionadas = {
            str(Path(ruta).resolve()): tuple(nombres)
            for ruta, nombres in hojas_seleccionadas.items() if nombres
        }
        disponibles = {str(Path(ruta).resolve()) for ruta in archivos}
        ausentes = set(hojas_seleccionadas) - disponibles
        if ausentes:
            raise RuntimeError('No están disponibles los archivos seleccionados: {}'.format(
                ', '.join(sorted(ausentes))))
        archivos = [a for a in archivos
                    if str(Path(a).resolve()) in hojas_seleccionadas]
    if not archivos:
        raise RuntimeError('No hay hojas o archivos seleccionados para procesar.')
    # El informe actual identifica archivos por nombre: no permitir homónimos
    # procedentes de subcarpetas para evitar asignar un resultado a otro libro.
    nombres = [Path(a).name.casefold() for a in archivos]
    if len(set(nombres)) != len(nombres):
        raise RuntimeError('Hay archivos con el mismo nombre en subcarpetas distintas; '
                           'asignales nombres diferentes antes de cargar.')
    log('Archivos encontrados: {}'.format(len(archivos)))
    for archivo in archivos:
        log('  - {}'.format(archivo))

    inicio_lectura = perf_counter()
    if registros_cache is None:
        registros, errores, avisos = leer_estructuras(
            archivos,
            fila_encabezado=cfg.getint('EXCEL', 'fila_encabezado', fallback=1),
            letra=cfg.get('EXCEL', 'letra', fallback='*'),
            hojas_seleccionadas=hojas_seleccionadas,
        )
    else:
        # Exclusivamente el Panel entrega esta caché tras verificar la huella
        # SHA-256 de los archivos y de configuracion.ini antes de ejecutarnos.
        # Los enlaces no modifican registros, solo cómo se compara con Access.
        registros, errores, avisos = registros_cache
        log('Se reutilizó la lectura Excel de la simulación previa (archivos verificados)')
    log('Registros válidos: {}; errores de Excel: {}; avisos: {}'.format(
        len(registros), len(errores), len(avisos)))
    log('Tiempo lectura Excel/ODS: {:.2f} s'.format(perf_counter() - inicio_lectura))
    if solo_excel or errores:
        if aplicar:
            raise RuntimeError('Hay errores de Excel: no se aplicó ningún cambio')
        reporte = crear_reporte(registros, errores, avisos)
        log('Reporte: {}'.format(reporte))
        return {'registros': len(registros), 'errores': len(errores),
                'avisos': len(avisos), 'reporte': str(reporte), 'simulacion': True,
                'huella_plan': None, 'plan': {}}
    if not registros:
        raise RuntimeError('No hay registros válidos para cargar')

    from access_operaciones import (
        abrir_access, preparar_operaciones, aplicar_operaciones, huella_plan,
        consultar_materiales_para_vincular, precargar_materiales,
        precargar_movimientos,
    )
    ruta_mdb = resolver_ruta(cfg.get('ACCESS', 'ruta_mdb'))
    usuario = cfg.getint('ACCESS', 'cod_usuario')
    driver = cfg.get('ACCESS', 'driver', fallback='Microsoft Access Driver (*.mdb)')
    conexion = abrir_access(ruta_mdb, driver)
    try:
        inicio_consulta = perf_counter()
        precargados = precargar_materiales(conexion, registros)
        log('Tiempo consulta agrupada de materiales: {:.2f} s ({} estructuras)'.format(
            perf_counter() - inicio_consulta, len(precargados)))
        movimientos = None
        if (cfg.getboolean('CARGA', 'validar_mov_taller', fallback=True)
                or vinculaciones):
            inicio_movimientos = perf_counter()
            movimientos = precargar_movimientos(conexion.cursor(), registros)
            log('Tiempo consulta agrupada de taller: {:.2f} s'.format(
                perf_counter() - inicio_movimientos))
        inicio_plan = perf_counter()
        plan = preparar_operaciones(
            conexion, registros,
            validar_movimientos=cfg.getboolean('CARGA', 'validar_mov_taller', fallback=True),
            decimales_kilos=cfg.getint('CARGA', 'decimales_kilos', fallback=5),
            log=log, vinculaciones=vinculaciones,
            materiales_precargados=precargados,
            movimientos_precargados=movimientos,
        )
        log('Tiempo validación y cálculo: {:.2f} s'.format(
            perf_counter() - inicio_plan))
        candidatos = (consultar_materiales_para_vincular(
            conexion, registros, precargados=precargados) if not aplicar else {})
    finally:
        conexion.close()

    resumen = Counter(op.accion for op in plan)
    firma = huella_plan(plan)
    log('Plan: {}'.format(', '.join('{}={}'.format(k, v) for k, v in sorted(resumen.items()))))
    log('Huella del plan: {}'.format(firma))
    if any(op.advertencia for op in plan):
        log('AVISO: algunos registros requieren atención (ver reporte)')
    reporte = crear_reporte(registros, errores, avisos, plan)
    log('Reporte del plan: {}'.format(reporte))

    if not aplicar:
        log('SIMULACIÓN: Base de datos y auditoría SIN modificaciones')
        return {'registros': len(registros), 'plan': dict(resumen),
                'errores': resumen.get('ERROR', 0), 'reporte': str(reporte),
                'huella_plan': firma, 'simulacion': True,
                 'candidatos': candidatos,
                 'registros_cache': (registros, errores, avisos)}
    if resumen.get('ERROR', 0):
        raise RuntimeError('Hay errores en el plan: no se aplicaron cambios')
    if firma != huella_esperada:
        raise RuntimeError('El plan cambió desde Simular (datos de Excel o de la base de datos). '
                           'Volvé a simular y revisar las diferencias')

    from auditoria_mdb import asegurar_auditoria
    # Las decisiones de vinculacion son reemplazos autorizables, incluso cuando
    # no hay ALTA. Esta seleccion debe coincidir con aplicar_operaciones().
    acciones_reemplazo = ('REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR')
    activos = [
        op for op in plan
        if op.accion == 'ALTA'
        or (op.accion in acciones_reemplazo and autorizar_reemplazos)
    ]
    # El traslado de archivos sucede únicamente DESPUÉS de una aplicación completa.
    # Tomamos la firma por archivo antes de escribir para evitar trasladar un Excel
    # modificado mientras la carga estaba ejecutándose.
    ruta_procesados = resolver_ruta(cfg.get('ORIGEN', 'carpeta_procesados', fallback=''))
    ruta_origen_mov = (resolver_ruta(cfg.get('ORIGEN', 'carpeta', fallback=''))
                       if origen == 'carpeta' else '')
    seleccion_mov = hojas_seleccionadas
    # Capturar el listado antes de mover archivos: luego los Excel pueden
    # dejar de existir en Pendientes, pero el TXT debe conservar las hojas.
    seleccion_historial = hojas_seleccionadas
    if seleccion_historial is None:
        from gestion_hojas import nombres_hojas
        seleccion_historial = {
            str(Path(a).resolve()): nombres_hojas(a) for a in archivos
        }
    firmas_mov = {}
    if ruta_procesados and ruta_origen_mov:
        from gestion_hojas import huella_archivo, nombres_hojas
        if seleccion_mov is None:
            seleccion_mov = {str(Path(a).resolve()): nombres_hojas(a) for a in archivos}
        firmas_mov = {str(Path(a).resolve()): huella_archivo(a) for a in archivos}

    if not activos:
        log('No hay cambios autorizados para aplicar')
        resultados = [(op, 'OMITIDO' if op.accion in ('REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR') else 'SIN_CAMBIOS')
                      for op in plan]
    else:
        ruta_auditoria = resolver_ruta(cfg.get('ACCESS', 'ruta_mdb_auditoria', fallback=''))
        auditoria, estado_auditoria = asegurar_auditoria(
            ruta_auditoria, driver, ruta_principal=ruta_mdb, log=log)
        log('Auditoría: {}'.format(estado_auditoria))
        try:
            conexion = abrir_access(ruta_mdb, driver)
            try:
                inicio_aplicacion = perf_counter()
                resultados = aplicar_operaciones(
                    conexion, auditoria, plan, usuario,
                    autorizar_reemplazos=autorizar_reemplazos, log=log,
                )
                log('Tiempo aplicación + auditoría: {:.2f} s'.format(
                    perf_counter() - inicio_aplicacion))
            finally:
                conexion.close()
        finally:
            auditoria.close()

    reporte_final = crear_reporte(registros, errores, avisos, plan, resultados=resultados)
    realizadas = Counter(op.accion for op, estado in resultados if estado == 'APLICADO')
    log('Reporte final: {}'.format(reporte_final))
    log('CARGA COMPLETADA: {} altas, {} reemplazos, {} cambios de códigos, '
        '{} bajas autorizadas; {} omitidos'.format(
        realizadas['ALTA'], realizadas['REEMPLAZAR'], realizadas['CAMBIO_CODIGOS'],
        realizadas['BAJA_SOBRANTE'] + realizadas['BAJA_ANTERIOR'],
        sum(estado == 'OMITIDO' for _, estado in resultados)))

    movidos, avisos_mov = [], []
    if ruta_procesados and ruta_origen_mov and seleccion_mov:
        from gestion_hojas import registrar_y_mover
        from vinculaciones import grupo_registro
        # Una hoja NO se considera completada si hubo un reemplazo rechazado.
        # De ese modo sigue disponible en la próxima selección.
        acciones_aplicadas = {id(op): estado for op, estado in resultados}
        por_hoja = {}
        for op in plan:
            r = op.registro
            if r.archivo == 'ACCESS (registro anterior)':
                continue  # Sobrante que no se originó en una hoja del Excel.
            clave = (r.archivo.casefold(), r.hoja)
            por_hoja.setdefault(clave, []).append(op)
        rechazados = set()
        for op in plan:
            if op.accion in ('BAJA_SOBRANTE', 'BAJA_ANTERIOR') and acciones_aplicadas.get(id(op)) != 'APLICADO':
                rechazados.add((''.join((op.registro.cod_producto,
                    op.registro.cod_modelo, op.registro.cod_tela,
                    op.registro.cod_color)),) + tuple(op.grupo_destino))
        completadas = {}
        for archivo, hojas in seleccion_mov.items():
            nombre = Path(archivo).name.casefold()
            for hoja in hojas:
                operaciones_hoja = por_hoja.get((nombre, hoja), ())
                if not operaciones_hoja:
                    continue  # Hoja vacía, no la damos por cargada.
                if any(op.accion in ('REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR')
                       and acciones_aplicadas.get(id(op)) != 'APLICADO'
                       for op in operaciones_hoja):
                    continue
                if any(grupo_registro(op.registro) in rechazados for op in operaciones_hoja):
                    continue
                completadas.setdefault(archivo, []).append(hoja)
        try:
            resultado_mov = registrar_y_mover(
                ruta_origen_mov, ruta_procesados, seleccion_mov, completadas,
                huellas_anteriores=firmas_mov, log=log)
            movidos = resultado_mov['movidos']
            avisos_mov = resultado_mov['avisos']
        except Exception as exc:
            # Una falla de archivos no debe confundir al operador: la base ya
            # confirmó cambios. Se informa sin afirmar que la carga falló.
            avisos_mov = ['Carga confirmada; no se pudo mover archivos: {}'.format(exc)]
            log('AVISO: ' + avisos_mov[0])
    # Historial permanente para el usuario: el JSON de gestion_hojas sigue
    # siendo solo un control tecnico de hojas pendientes y puede quedar vacio.
    # Se genera exclusivamente despues de terminar la aplicacion; NUNCA en
    # Simular/Validar. Una falla al escribir el TXT no revierte la carga ya hecha.
    historial_txt = ''
    avisos_historial = []
    try:
        from historial_cargas import guardar_historial
        carpeta_control_origen = resolver_ruta(cfg.get('ORIGEN', 'carpeta', fallback=''))
        historial_txt = str(guardar_historial(
            carpeta_control_origen, plan, resultados, archivos,
            hojas_seleccionadas=seleccion_historial,
            reporte_csv=str(reporte_final), archivos_movidos=movidos,
        ))
        log('Historial TXT de carga: {}'.format(historial_txt))
    except Exception as exc:
        aviso = 'Carga aplicada, pero no se pudo guardar el historial TXT: {}'.format(exc)
        avisos_historial.append(aviso)
        log('AVISO: ' + aviso)
    return {'registros': len(registros), 'plan': dict(resumen),
            'aplicadas': dict(realizadas), 'reporte': str(reporte_final),
            'simulacion': False, 'archivos_movidos': movidos,
            'avisos_movimiento': avisos_mov, 'historial_txt': historial_txt,
            'avisos_historial': avisos_historial}


def main():
    """Entrada de consola, con confirmación explícita de reemplazos."""
    parser = argparse.ArgumentParser(description='Importador de estructuras Sonder')
    fuente = parser.add_mutually_exclusive_group()
    fuente.add_argument('--local', nargs='+', metavar='ARCHIVO',
                        help='Planillas concretas en vez de la carpeta configurada')
    fuente.add_argument('--carpeta', metavar='DIRECTORIO',
                        help='Carpeta de entrada alternativa')
    parser.add_argument('--solo-excel', action='store_true')
    parser.add_argument('--aplicar', action='store_true')
    parser.add_argument('--huella-plan', default=None,
                        help='Firma emitida por la simulación, obligatoria al aplicar')
    parser.add_argument('--autorizar-reemplazos', action='store_true',
                        help='Autoriza reemplazar las filas diferentes; si se omite, solo altas')
    args = parser.parse_args()
    try:
        resultado = ejecutar(
            origen='local' if args.local else 'carpeta',
            archivos=args.local, aplicar=args.aplicar,
            autorizar_reemplazos=args.autorizar_reemplazos,
            huella_esperada=args.huella_plan,
            solo_excel=args.solo_excel, carpeta=args.carpeta,
        )
        return 0 if resultado.get('errores', 0) == 0 else 2
    except Exception as exc:
        print('ERROR:', exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
