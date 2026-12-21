#Equivalencia funcional con el Boton2:
#  1) DELETE ultimoPrecioMateria
#  2) INSERT desde sub_material: precio, nroprov, Fecha_carga
#  3) UPDATE materiales_necesarios.ultimo_precio por las tres claves de material

import argparse
import logging
import os
from pathlib import Path
import shutil
import struct
import sys
import time
import uuid
import pyodbc

MAX_KIB = 1980000
CLAVES_MATERIAL = ('cod_material', 
                   'cod_sub_material', 
                   'cod_color')
# Claves para subdividir actualizaciones grandes sin depender de un ID.
PARTICIONES = ('cod_producto', 
               'cod_modelo', 
               'cod_tela',
               'cod_talle',
               'cod_color', 
               'letra', 
               'cod_material', 
               'cod_sub_material', 
               'color')

SQL_LIMPIAR = 'DELETE FROM [UltimoPrecioMateria]'
SQL_CARGAR = '''
    INSERT INTO [UltimoPrecioMateria]
        ([cod_material], 
        [cod_sub_material], 
        [cod_color], 
        [precio_2], 
        [cod_proveedor], 
        [fecha])
    SELECT 
        [cod_material], 
        [cod_sub_material], 
        [cod_color], 
        [precio], 
        [nroprov], 
        [Fecha_carga]
    FROM [sub_material]
'''

SQL_ACTUALIZAR = '''
    UPDATE [UltimoPrecioMateria] AS p
    INNER JOIN [materiales_necesarios] AS m
        ON p.[cod_color] = m.[color]
        AND p.[cod_sub_material] = m.[cod_sub_material]
        AND p.[cod_material] = m.[cod_material]
    SET m.[ultimo_precio] = p.[precio_2]
'''



# ============================================================================
# REGISTRO DE EJECUCION - interfaz estable de mensajes para el panel
# ============================================================================
# El motor sigue generando internamente sus mensajes técnicos, pero el usuario
# solo ve eventos INICIO/FIN con fecha, hora y duración. Los avisos y errores
# completos quedan en un registro técnico aparte para diagnosticar fallas.
import functools
import re

def _formatear_evento_visible(mensaje):
    """Aplica tres niveles discretos: boton destacado, etapa y tarea.

    Boton: separador amplio. Etapa: una linea indentada sin adornos.
    Tarea: nombre y duracion con mayor sangria. La fecha/hora la escribe
    cada handler de logging para consola y archivo operativo.
    """
    if mensaje.startswith('@T@'):
        mensaje = mensaje[3:]

    partes = mensaje.split(' | ', 2)
    accion = partes[0] if partes else ''
    nombre = partes[1] if len(partes) > 1 else ''
    detalle = ' | ' + partes[2] if len(partes) > 2 else ''

    # Solo el inicio/cierre GENERAL del boton es un titulo principal.
    coincidencia_boton = re.fullmatch(r'(?:Recalculo\s+)?Bot[oó]n\s+([1-4])', nombre, flags=re.I)

    if coincidencia_boton:
        numero = coincidencia_boton.group(1)
        return '==================== BOTON {} | {}{} ===================='.format(
            numero, accion, detalle)

    # Etapas sin guiones horizontales: subordinadas visualmente al boton.
    coincidencia_etapa = re.match(r'^Etapa\s+(\d+)(?:/(\d+))?(?:\s*[-:–]\s*|\s+)(.*)$',
                                  nombre, flags=re.I)
    
    if coincidencia_etapa:
        indice, total, descripcion = coincidencia_etapa.groups()
        identificador = '{}{}'.format(int(indice), '/{}'.format(total) if total else '')
        return '  Etapa {} | {} | {}{}'.format(identificador, accion, descripcion.strip(), detalle)

    # Tareas: contenido minimo, sin progresos ni cantidades de trabajo.
    return '    {} | {}{}'.format(accion, nombre, detalle)


class _SalidaBreve(logging.Handler):
    """Muestra tareas y errores."""
    
    def __init__(self, stream):
        """Inicializa el objeto con los recursos necesarios para su ejecución."""
        super().__init__(logging.INFO)
        self.stream = stream

    def emit(self, record):
        """Escribe el evento operativo breve en la salida configurada."""
        try:
            mensaje = record.getMessage()
            if mensaje.startswith('@T@'):
                mensaje = mensaje[3:]
            elif record.levelno >= logging.ERROR:
                mensaje = 'ERROR | ' + mensaje[:240]
            else:
                return
            momento = time.strftime('%d/%m/%Y %H:%M:%S', time.localtime(record.created))
            linea = '{} | {}\n'.format(momento, _formatear_evento_visible(mensaje))
            # En Windows Server 2008 R2 la codificacion predeterminada de la
            # consola puede ser CP1252. El panel SIEMPRE lee UTF-8; enviar los
            # bytes UTF-8 directamente evita que los acentos lleguen corruptos.
            if (hasattr(self.stream, 'buffer') and self.stream.buffer is not None
                    and not getattr(self.stream, 'isatty', lambda: False)()):
                self.stream.buffer.write(linea.encode('utf-8'))
                self.stream.buffer.flush()
            else:
                self.stream.write(linea)
                self.stream.flush()
        except Exception:
            self.handleError(record)


def configurar_log_breve(nombre_archivo):
    """Configura salida concisa y guarda trazas técnicas solamente ante avisos/errores."""
    raiz_programa = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
                     else Path(__file__).resolve().parent)
    # PyInstaller --onedir deja cada ejecutable en una subcarpeta de la distribución.
    # Compartimos /logs y configuracion.ini desde la carpeta contenedora.
    
    if getattr(sys, 'frozen', False) and raiz_programa.name == Path(sys.executable).stem:
        raiz_programa = raiz_programa.parent
    
    carpeta = raiz_programa / 'logs'
    carpeta.mkdir(parents=True, exist_ok=True)
    raiz = logging.getLogger()
    
    for anterior in list(raiz.handlers):
        raiz.removeHandler(anterior)
        anterior.close()
    
    raiz.setLevel(logging.INFO)
    h_breve = logging.FileHandler(str(carpeta / nombre_archivo), encoding='utf-8')
    h_breve.setFormatter(logging.Formatter('%(asctime)s | %(message)s', '%d/%m/%Y %H:%M:%S'))
    
    class _FiltroBreve(logging.Filter):
        """Acepta solo los eventos explícitos y los errores importantes."""
    
        def filter(self, record):
            """Acepta únicamente los mensajes visibles de tareas del proceso."""
            return record.getMessage().startswith('@T@')
    
    h_breve.addFilter(_FiltroBreve())
    # Escribimos el mismo evento, sin el prefijo, en consola y archivo breve.
    
    class _QuitarMarca(logging.Formatter):
        """Elimina la marca interna al formatear el mensaje."""
    
        def format(self, record):
            """Convierte el evento interno al formato visible con fecha y hora."""
            copia = logging.makeLogRecord(record.__dict__.copy())
            copia.msg = _formatear_evento_visible(copia.getMessage())
            copia.args = ()
            return super().format(copia)
    
    h_breve.setFormatter(_QuitarMarca('%(asctime)s | %(message)s', '%d/%m/%Y %H:%M:%S'))
    raiz.addHandler(h_breve)
    raiz.addHandler(_SalidaBreve(sys.stdout))
    h_errores = logging.FileHandler(str(carpeta / nombre_archivo.replace('.log', '_Errores.log')), encoding='utf-8')
    h_errores.setLevel(logging.WARNING)
    h_errores.setFormatter(logging.Formatter('%(asctime)s | %(levelname)s | %(message)s'))
    raiz.addHandler(h_errores)
    
    return carpeta


def evento_inicio(nombre):
    """Notifica el inicio de una tarea sin exponer detalles de tablas o registros."""
    logging.info('@T@INICIO | %s', nombre)


def evento_fin(nombre, comienzo):
    """Notifica el fin y la duración de una tarea mediante reloj monotónico."""
    logging.info('@T@FIN | %s | %.2f s', nombre, time.perf_counter()-comienzo)


def tarea(nombre):
    """Cronometra una función manteniendo sus parámetros, retorno y excepciones."""
    
    def decorar(funcion):
        """Crea el envoltorio de medición de una tarea."""
        @functools.wraps(funcion)
    
        def ejecutada(*args, **kwargs):
            """Ejecuta la función conservando parámetros, resultado y excepciones."""
            inicio = time.perf_counter()
            evento_inicio(nombre)
    
            try:
                resultado = funcion(*args, **kwargs)
            except BaseException:
                logging.info('@T@INTERRUMPIDO | %s | %.2f s', nombre,
                             time.perf_counter()-inicio)
                raise
    
            evento_fin(nombre, inicio)
    
            return resultado
    
        return ejecutada
    
    return decorar

def rutas_salida():
    """Crea el directorio local donde se guardan informes de ejecución."""
    carpeta = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
               else Path(__file__).resolve().parent)
    
    if getattr(sys, 'frozen', False) and carpeta.name == Path(sys.executable).stem:
        carpeta = carpeta.parent

    carpeta_logs = carpeta / 'logs'
    carpeta_logs.mkdir(parents=True, exist_ok=True)

    return carpeta_logs


def configurar_log(carpeta_logs):
    """Inicia los mensajes breves, conservando las trazas de error por separado."""
    configurar_log_breve('Recalculo_Boton2.log')


def validar_base(base):
    # Evitar modificar involuntariamente la MDB de produccion por ruta UNC/red.
    """Exige una base MDB local y Python de 32 bits."""
    base = base.resolve()

    if not base.is_file() or base.suffix.lower() != '.mdb' or 'gesina' not in base.stem.lower():
        raise ValueError('Indicar una copia local existente de gesinaN.mdb')
    
    nombre = str(base).lower()
    
    if base.stat().st_size / 1024 > MAX_KIB:
        raise ValueError('La base supera el limite definido para MDB')
    
    if struct.calcsize('P') * 8 != 32:
        raise RuntimeError('Debe usarse Python de 32 bits')
    
    return base


def driver_access():
    """Selecciona un controlador Access ODBC disponible."""
    presentes = pyodbc.drivers()

    for nombre in ('Microsoft Access Driver (*.mdb)',
                   'Microsoft Access Driver (*.mdb, *.accdb)'):
                   
        if nombre in presentes:
            return nombre
        
    raise RuntimeError('No hay driver Access ODBC x86: {}'.format(presentes))


def conectar(base, driver, solo_lectura=False):
    """Abre la base en lectura o escritura, según el contexto."""
    cad = 'DRIVER={{{}}};DBQ={};'.format(driver, base)
    
    if solo_lectura:
        cad += 'READONLY=1;'
    
    return pyodbc.connect(cad, autocommit=solo_lectura)


@tarea('Verificar MDB')
def verificar_mdb(base, driver):
    """Verificacion rapida: apertura y tablas clave; no equivale a integridad completa."""
    if not base.exists() or base.stat().st_size == 0:
        raise RuntimeError('MDB inexistente o vacio: {}'.format(base))
    
    cn = conectar(base, driver, solo_lectura=True)

    try:
        cur = cn.cursor()

        try:
            for tabla, col in (('materiales_necesarios', 'ultimo_precio'),
                               ('UltimoPrecioMateria', 'precio_2'),
                               ('sub_material', 'precio')):
                cur.execute('SELECT TOP 1 [{}] FROM [{}]'.format(col, tabla))
                cur.fetchone()
        finally:
            cur.close()

    finally:
        cn.close()


def comprobar_precios_sin_ambiguedad(cn):
    """Evita updates no deterministas si existen dos precios para una misma clave."""
    cur = cn.cursor()

    try:
        sql = '''
            SELECT TOP 1 
                [cod_material], 
                [cod_sub_material], 
                [cod_color], 
                Count(*) AS n
            FROM [UltimoPrecioMateria]
            GROUP BY 
                [cod_material],
                [cod_sub_material], 
                [cod_color]
            HAVING Count(*) > 1
            '''
        cur.execute(sql)
        duplicado = cur.fetchone()

        if duplicado:
            raise ValueError('Claves repetidas en UltimoPrecioMateria: {}. Revisar antes de actualizar precios.'.format(tuple(duplicado)))
        
    finally:
        cur.close()


def sql_condicion(prefijo, alias='m'):
    """Construye el filtro parametrizado de un grupo de materiales."""
    partes, params = [], []

    for campo, valor in prefijo:

        if valor is None:
            partes.append('{}. [{}] IS NULL'.format(alias, campo).replace('. [', '.['))
        else:
            partes.append('{}. [{}] = ?'.format(alias, campo).replace('. [', '.['))
            params.append(valor)
            
    return (' WHERE ' + ' AND '.join(partes) if partes else ''), params


def particiones_recursivas(cn, limite):
    """Agrupa por claves existentes, sin leer 1,7 millones de filas en RAM.

    Crea filtros cuya cantidad maxima es <= limite (contando tambien filas sin precio).
    Nunca parte una clave completa: si mas de `limite` filas son indistinguibles, aborta de manera segura sin publicar.
    """
    cur = cn.cursor()

    try:
        pendientes = [((), 0)]
        final = []

        while pendientes:
            prefijo, profundidad = pendientes.pop()

            if profundidad >= len(PARTICIONES):
                raise RuntimeError('No se puede particionar un grupo de claves identicas')
            
            campo = PARTICIONES[profundidad]
            condicion, params = sql_condicion(prefijo)
            sql = ('''
                    SELECT 
                        m.[{}], 
                        Count(*) AS n FROM [materiales_necesarios] AS m{} 
                    GROUP BY m.[{}]
                   '''.format(campo, condicion, campo))
            cur.execute(sql, *params)

            for valor, cantidad in cur.fetchall():
                nuevo = prefijo + ((campo, valor),)

                if cantidad <= limite:
                    final.append((nuevo, int(cantidad)))
                elif profundidad + 1 < len(PARTICIONES):
                    pendientes.append((nuevo, profundidad + 1))
                else:
                    raise RuntimeError('Hay {} filas con exactamente los mismos nueve codigos: {}. '
                                       'Reducir esta duplicacion antes de continuar.'.format(cantidad, nuevo))
                
        return final
    
    finally:
        cur.close()


@tarea('Cálculos de precios')
def procesar(cn, usuario, lote):
    """Reconstruye precios y actualiza ultimo_precio conservando la lógica VB."""
    inicio = time.perf_counter()
    cur = cn.cursor()

    try:
        # Auditoria: solo se confirmara al publicar todo el MDB trabajado.
        cur.execute('''
                    INSERT INTO [VerificacionRecalculo] 
                        ([Tipo], 
                        [Fecha], 
                        [Hora_Ini], 
                        [Cod_Usuario]) 
                    VALUES (2, Date(), Time(), ?)
                    ''', 
                    usuario)
        operacion = cur.execute('''
                                SELECT MAX([nro_operacion]) 
                                FROM [VerificacionRecalculo] 
                                WHERE [Tipo]=2
                                ''').fetchone()[0]
        
        if operacion is None:
            raise RuntimeError('No se pudo crear la auditoria de boton 2')
        
        cn.commit()

        t = time.perf_counter()

        evento_inicio('Etapa 1/3 - Reconstruir tabla de precios')
        cur.execute(SQL_LIMPIAR)
        cn.commit()
        cur.execute(SQL_CARGAR)
        cn.commit()
        comprobar_precios_sin_ambiguedad(cn)

        evento_fin('Etapa 1/3 - Reconstruir tabla de precios', t)

        t = time.perf_counter()

        evento_inicio('Etapa 2/3 - Preparar particiones')
        particiones = particiones_recursivas(cn, lote)
        logging.info('Particiones calculadas: %d | maximo por particion: %d', len(particiones), lote)
        evento_fin('Etapa 2/3 - Preparar particiones', t)

        t = time.perf_counter()
        evento_inicio('Etapa 3/3 - Actualizar precios de materiales')
        estimado = 0

        for i, (prefijo, numero_filas) in enumerate(particiones, 1):
            filtro, params = sql_condicion(prefijo)
            cur.execute(SQL_ACTUALIZAR + filtro, *params)
            cn.commit()
            estimado += numero_filas

            if i % 250 == 0 or i == len(particiones):
                logging.info('PROGRESO | grupos %d/%d | filas examinadas aprox. %d | %.1fs',
                             i, len(particiones), estimado, time.perf_counter() - t)
                
        evento_fin('Etapa 3/3 - Actualizar precios de materiales', t)

        cur.execute('UPDATE [VerificacionRecalculo] '
                    'SET [Hora_Fin]=Time(), [Notificado]=False WHERE [nro_operacion]=?', operacion)
        cn.commit()
        logging.info('CALCULOS TERMINADOS EN COPIA | %.2f s', time.perf_counter() - inicio)

    finally:
        cur.close()


@tarea('Publicar base actualizada')
def publicar(base, temporal, driver):
    """Publicacion sin segunda copia: renombra con intento de restauracion."""
    respaldo = base.with_name(
        base.stem + time.strftime('%d%m%Y.%H%M')
        + '_' + uuid.uuid4().hex[:3] + '.mdb'
    )
   
    if respaldo.exists():
        raise FileExistsError(str(respaldo))
    movida = False

    try:
        os.rename(str(base), str(respaldo))
        movida = True
        os.rename(str(temporal), str(base))
        verificar_mdb(base, driver)
        logging.info('PUBLICACION VALIDADA: MDB actualizada y legible')
    except Exception:
        logging.exception('Error de publicacion; intentando recuperar la MDB anterior')

        if movida:

            try:
                os.replace(str(respaldo), str(base))
                logging.error('RECUPERACION COMPLETADA: restaurada la MDB anterior')
            except Exception:
                logging.exception('RECUPERACION FALLIDA: respaldo disponible en %s', respaldo)
                raise RuntimeError('Restaurar manualmente la MDB desde {}'.format(respaldo))

        raise
    else:

        try:
            respaldo.unlink()
            logging.info('Respaldo temporal eliminado')
        except OSError:
            logging.warning('No se pudo eliminar respaldo de una publicacion exitosa: %s', respaldo)


def ejecutar(base, aplicar, usuario, lote):
    """Ejecuta el recálculo sobre una copia y publica cuando se indica --aplicar."""
    base = validar_base(base)
    driver = driver_access()
    temporal = base.with_name(base.stem + '_recalculo_boton2_trabajo_' + uuid.uuid4().hex[:2] + '.mdb')
    cn = None

    try:
        t = time.perf_counter()
        shutil.copy2(str(base), str(temporal))
        logging.info('TIEMPO | copia inicial | %.2f s', time.perf_counter() - t)
        cn = conectar(temporal, driver)
        procesar(cn, usuario, lote)
        cn.close()
        cn = None

        if aplicar:
            verificar_mdb(temporal, driver)
            t = time.perf_counter()
            publicar(base, temporal, driver)
            logging.info('TIEMPO | publicar base | %.2f s', time.perf_counter() - t)
        else:
            logging.info('MODO PRUEBA: copia de trabajo descartada; entrada sin cambios')

    finally:

        if cn is not None:

            try:
                cn.rollback()
                cn.close()
            except Exception:
                logging.exception('Error al cerrar la copia de trabajo')

        if temporal.exists():

            try:
                temporal.unlink()
            except OSError:
                logging.warning('No se pudo eliminar copia temporal %s', temporal)


def main():
    """Prepara argumentos, registros y código de salida."""
    parser = argparse.ArgumentParser(description='RECALCULO Sonder - boton 2 / Actualizar Precios')

    parser.add_argument('--base', 
                        required=True, 
                        type=Path)
    
    parser.add_argument('--aplicar', 
                        action='store_true', 
                        help='Publicar resultado en base de prueba')
    
    parser.add_argument('--usuario', 
                        type=int, 
                        default=0)
    
    parser.add_argument('--lote', 
                        type=int, 
                        default=8000)
    
    args = parser.parse_args()

    configurar_log(rutas_salida())
    t = time.perf_counter()
    evento_inicio('Recalculo Botón 2')
    modo = 'APLICAR' if args.aplicar else 'PRUEBA'

    logging.info('=' * 72)
    logging.info('INICIO DEL PROCESO | RECALCULO - BOTON 2 (ACTUALIZAR PRECIOS)')
    logging.info('Modo: %s | Lote: %d | Base: %s', modo, args.lote, args.base)
    logging.info('-' * 72)

    exito = False
    
    try:
        ejecutar(args.base, args.aplicar, args.usuario, args.lote)
        exito = True
        return 0
    except Exception:
        logging.exception('ERROR GENERAL: revisar si se requiere recuperacion')
        return 1
    finally:
        logging.info('-' * 72)
        logging.info('FIN DEL PROCESO | ESTADO: %s | MODO: %s', 'EXITOSO' if exito else 'ERROR', modo)
        logging.info('@T@%s | Recalculo Botón 2 | %.2f s',
                     'FIN' if exito else 'ERROR', time.perf_counter()-t)
        logging.info('=' * 72)


if __name__ == '__main__':
    sys.exit(main())
