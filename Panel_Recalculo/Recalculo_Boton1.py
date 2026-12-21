# Python 3.8.10 x86 / Access MDB.
# 1) Crea una copia temporal de la base indicada.
# 2) Omite por defecto el barrido de duplicados para evitar una lectura
#    adicional de la tabla completa. Solo --con-reporte-duplicados lo activa.
# 3) Recalcula cantidades con consultas SQL agrupadas, en lotes.
# 4) Exporta y elimina materiales sin sub_material de la copia temporal.
# 6) Verifica el resultado y revierte el reemplazo final si falla.
# 8) Elimina el respaldo solo tras validar el resultado final.

import argparse
import csv
import gc
import logging
import math
import os
from pathlib import Path
import shutil
import struct
import sys
import time
import uuid
import pyodbc

MAX_KIB = 1980000
CLAVES = ('cod_producto', 
          'cod_modelo', 
          'cod_tela', 
          'cod_talle',
          'cod_color', 
          'letra', 
          'cod_material', 
          'cod_sub_material', 
          'color')

CONSULTA = """
    SELECT 
        m.cod_producto, 
        m.cod_modelo, 
        m.cod_tela, 
        m.cod_talle,
        m.cod_color, 
        m.letra,
        m.cod_material, 
        m.Cod_sub_material, 
        m.color,
        m.m2, 
        s.Ancho, 
        s.Rinde, 
        s.rindeficha, 
        s.anchoficha
    FROM materiales_necesarios AS m 
    INNER JOIN sub_material AS s
        ON  m.cod_material=s.cod_material 
        AND m.cod_sub_material=s.cod_sub_material 
        AND m.color=s.cod_color
    WHERE m.cod_material='001' 
          AND (m.cod_producto & 
               m.cod_modelo & 
               m.cod_tela & 
               m.cod_talle & 
               m.cod_color) NOT IN ('09999999999','09899999999','09799999999','09699999999')
"""

HUERFANOS = """
    SELECT 
        m.cod_producto, 
        m.cod_modelo, 
        m.cod_tela, 
        m.cod_talle,
        m.cod_color, 
        m.letra, 
        m.cod_material, 
        m.cod_sub_material, 
        m.color
    FROM materiales_necesarios AS m 
    LEFT JOIN sub_material AS s
        ON m.color = s.cod_color 
        AND m.cod_sub_material = s.cod_sub_material
        AND m.cod_material = s.cod_material
    WHERE s.cod_material IS NULL
"""

FILTRO = ' AND '.join('[{}]=?'.format(c) for c in CLAVES)
BORRAR = 'DELETE FROM [materiales_necesarios] WHERE ' + FILTRO

import functools
import re

def _formatear_evento_visible(mensaje):
    """Aplica tres niveles discretos: boton destacado, etapa y tarea.

    Boton: separador amplio.

    Etapa: una linea indentada sin adornos.

    Tarea: nombre y duracion con mayor sangria.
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
        return '==================== BOTON {} | {}{} ===================='.format(numero, accion, detalle)

    # Etapas sin guiones horizontales: subordinadas visualmente al boton.
    coincidencia_etapa = re.match(r'^Etapa\s+(\d+)(?:/(\d+))?(?:\s*[-:–]\s*|\s+)(.*)$', nombre, flags=re.I)
    
    if coincidencia_etapa:
        indice, total, descripcion = coincidencia_etapa.groups()
        identificador = '{}{}'.format(int(indice), '/{}'.format(total) if total else '')
        return '  Etapa {} | {} | {}{}'.format(identificador, accion, descripcion.strip(), detalle)

    # Tareas: contenido minimo, sin progresos ni cantidades de trabajo.
    return '    {} | {}{}'.format(accion, nombre, detalle)


class _SalidaBreve(logging.Handler):
    """Muestra tareas y errores, omitiendo cantidades y mensajes de diagnóstico."""
    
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

def validar_base(ruta):
    """Valida existencia, extensión, tamaño y localización segura de la MDB."""
    ruta = ruta.resolve()

    if not ruta.is_file() or ruta.suffix.lower() != '.mdb' or 'gesina' not in ruta.stem.lower():
        raise ValueError('Indica una copia local existente de gesinaN.mdb')
    
    nombre = str(ruta).lower()
    
    if ruta.stat().st_size / 1024 > MAX_KIB:
        raise ValueError('MDB supera el limite de tamano del Visual Basic')
    
    return ruta


def driver_access():
    """Obtiene el driver ODBC Access compatible con Python x86."""
    candidatos = ('Microsoft Access Driver (*.mdb)',
                  'Microsoft Access Driver (*.mdb, *.accdb)')
    actuales = pyodbc.drivers()

    for candidato in candidatos:

        if candidato in actuales:
            return candidato
        
    raise RuntimeError('No hay driver ODBC Access x86: {}'.format(actuales))


def num(valor, campo, clave):
    """Convierte un valor a número finito y rechaza NULL o anomalías."""
    if valor is None:
        raise ValueError('NULL en {} para {}'.format(campo, clave))
    
    resultado = float(valor)

    if not math.isfinite(resultado):
        raise ValueError('Numero no finito en {} para {}'.format(campo, clave))
    
    return resultado


@tarea('Exportar materiales sin catálogo')
def exportar_huerfanos(filas, ruta_csv):
    # Registra los materiales sin catalogo antes de eliminarlos de la copia.
    """Escribe en CSV las claves sin correspondencia en el catálogo de materiales."""
    with ruta_csv.open('w', newline='', encoding='utf-8-sig') as archivo:
        writer = csv.writer(archivo, delimiter=';')
        writer.writerow(CLAVES)
        writer.writerows(tuple(fila) for fila in filas)

    logging.info('CSV sin sub_material: %s | filas=%d', ruta_csv, len(filas))


# Identifica grupos con exactamente los mismos nueve codigos y M2 diferentes.
# Se ejecuta sobre la copia de trabajo, por lo que no cambia la base de entrada.
CAMPOS_SQL = ', '.join('[{}]'.format(c) for c in CLAVES)

CONSULTA_DUPLICADOS = '''
    SELECT 
        {campos}, 
        Count(*) AS cantidad_registros,
        Min([m2]) AS m2_minimo, 
        Max([m2]) AS m2_maximo
    FROM [materiales_necesarios]
    GROUP BY {campos}
    HAVING Min([m2]) <> Max([m2])
'''.format(campos=CAMPOS_SQL)


@tarea('Análisis de duplicados (opcional)')
def exportar_duplicados(con, ruta_csv):
    # Exporta todas las filas de grupos con claves iguales y m2 diferentes.
    """Busca claves repetidas con m2 distinto y registra sus detalles en CSV."""
    if ruta_csv.exists():
        ruta_csv.unlink()  # Evita confundir un reporte de otra ejecucion con el actual.

    cursor = con.cursor()
    detalle = con.cursor()
    grupos = 0
    registros = 0
    
    try:
        cursor.execute(CONSULTA_DUPLICADOS)
        archivo = None

        try:

            for grupo in cursor:

                if archivo is None:
                    archivo = ruta_csv.open('w', newline='', encoding='utf-8-sig')
                    writer = csv.writer(archivo, delimiter=';')
                    writer.writerow(list(CLAVES) + ['m2', 'cantidad', 'cant_rinde_prov',
                                                   'registros_grupo', 'm2_minimo', 'm2_maximo'])
                    
                grupos += 1
                clave = tuple(grupo[:len(CLAVES)])
                condiciones = []
                parametros = []

                for nombre, valor in zip(CLAVES, clave):

                    if valor is None:
                        condiciones.append('[{}] IS NULL'.format(nombre))
                    else:
                        condiciones.append('[{}] = ?'.format(nombre))
                        parametros.append(valor)

                sql = ('''
                        SELECT 
                            {}, 
                            [m2], 
                            [cantidad], 
                            [cant_rinde_prov]
                        FROM [materiales_necesarios] 
                        WHERE {} 
                        ORDER BY [m2]
                        '''.format(CAMPOS_SQL, ' AND '.join(condiciones)))
                detalle.execute(sql, *parametros)
                
                for fila in detalle:
                    writer.writerow(list(fila) + [grupo[len(CLAVES)], grupo[len(CLAVES)+1], grupo[len(CLAVES)+2]])
                    registros += 1

        finally:

            if archivo is not None:
                archivo.close()

    finally:
        cursor.close()
        detalle.close()

    logging.info('Duplicados con m2 diferente: grupos=%d | registros=%d | CSV=%s',
                 grupos, registros, ruta_csv if grupos else 'no generado')
    
    return grupos, registros


# Operacion por conjuntos: NO agrega tablas, indices ni columnas en Access.
# El motor Access realiza la division/redondeo. Comparar con el Visual Basic:
# SQL Round usa redondeo bancario y VB Format puede diferir en empates.
# IIf en Access puede evaluar ambas ramas: se protege la division entre cero.
SQL_UPDATE_MASIVO = """
    UPDATE [materiales_necesarios] AS m
    INNER JOIN [sub_material] AS s
        ON m.[cod_material] = s.[cod_material]
        AND m.[cod_sub_material] = s.[cod_sub_material]
        AND m.[color] = s.[cod_color]
    SET m.[cantidad] = Round(m.[m2]/(s.[Ancho]*s.[Rinde]),5),
        m.[cant_rinde_prov] = IIf(s.[rindeficha]=0, 
                                  0, 
                                  Round(m.[m2]/IIf(s.[rindeficha]=0,
                                        1,
                                        s.[anchoficha]*s.[rindeficha]),
                                    5)
                                )
    WHERE m.[cod_material]='001'
        AND (m.[cod_producto] & 
            m.[cod_modelo] & 
            m.[cod_tela]
            & m.[cod_talle] & 
            m.[cod_color]) NOT IN ('09999999999','09899999999','09799999999','09699999999')
"""


# Particion adaptativa: solo usa las nueve columnas de clave existentes.
# Subdivide hasta que cada UPDATE afecte aproximadamente <= lote registros.
COLUMNAS_PARTICION = CLAVES[:6] + CLAVES[7:]


@tarea('Preparar particiones de materiales')
def crear_particiones(filas, limite):
    """Divide los materiales en grupos de tamaño acotado para Jet."""
    grupos = [((), list(range(len(filas))))]
    para_ejecutar = []

    for profundidad, campo in enumerate(COLUMNAS_PARTICION):
        restantes = []

        for prefijo, indices in grupos:

            if len(indices) <= limite:
                para_ejecutar.append((prefijo, len(indices)))
                continue

            subgrupos = {}
            columna = CLAVES.index(campo)

            for i in indices:
                valor = filas[i][columna]
                subgrupos.setdefault(valor, []).append(i)

            for valor, ids in subgrupos.items():
                restantes.append((prefijo + ((campo, valor),), ids))

        grupos = restantes

    for prefijo, indices in grupos:

        if len(indices) > limite:
            raise RuntimeError('Una clave completa contiene {} filas (maximo {}). '
                               'No se puede fraccionar sin identificador unico'.format(len(indices), limite))
        
        para_ejecutar.append((prefijo, len(indices)))

    # Agrupaciones que pudieron quedar sin particionar se procesan igual.
    return para_ejecutar


@tarea('Cálculos y depuración de materiales')
def procesar(cn, usuario, lote, ruta_reporte, ruta_duplicados, revisar_duplicados=False):
    """Calcula cantidades textiles y depura materiales huérfanos sobre copia."""
    lectura = cn.cursor()
    escritura = cn.cursor()
    inicio = time.perf_counter()
    total_esperado = 0

    try:
        escritura.execute('''
                        INSERT INTO [VerificacionRecalculo]
                            ([Tipo],
                            [Fecha],
                            [Hora_Ini],
                            [Cod_Usuario]) 
                        VALUES 
                            (1,
                            Date(),
                            Time(),
                            ?)
                            ''', usuario)
        operacion = escritura.execute('''
                                      SELECT MAX([nro_operacion])
                                      FROM [VerificacionRecalculo] 
                                      WHERE [Tipo]=1
                                      ''').fetchone()[0]
        
        if operacion is None:
            raise RuntimeError('No se pudo crear registro de verificacion')
        cn.commit()

        # Informe de anomalias de la tabla completa ANTES de modificar cantidades.
        if revisar_duplicados:
            t0 = time.perf_counter()
            exportar_duplicados(cn, ruta_duplicados)
            logging.info('TIEMPO | deteccion duplicados | %.2f s', time.perf_counter()-t0)
        else:
            # Modo predeterminado: no recorrer toda materiales_necesarios para
            # generar el informe de duplicados. La validación de cantidades
            # y la depuración de materiales sin catálogo SI se mantienen.
            logging.info('Duplicados: barrido omitido; CSV anterior sin modificar')

        t_etapa_cantidades = time.perf_counter()
        evento_inicio('Etapa 1/2 - Calcular cantidades textiles')
        t0 = time.perf_counter()
        evento_inicio('Leer materiales textiles')
        filas = lectura.execute(CONSULTA).fetchall()
        evento_fin('Leer materiales textiles', t0)

        logging.info('TIEMPO | lectura de materiales | %.2f s', time.perf_counter()-t0)
        logging.info('Materiales textiles seleccionados: %d', len(filas))

        # La validacion se efectua ANTES de cualquier UPDATE. La division y el
        # redondeo se ejecutan en Access para cada grupo, evitando 155 mil SQL.
        for fila in filas:
            clave = tuple(fila[:9])

            if any(fila[CLAVES.index(c)] is None for c in COLUMNAS_PARTICION):
                raise ValueError('Clave con NULL no compatible con particion SQL: {}'.format(clave))
            
            m2 = num(fila[9], 'm2', clave)
            ancho = num(fila[10], 'ancho', clave)
            rinde = num(fila[11], 'rinde', clave)

            if ancho == 0 or rinde == 0:
                raise ZeroDivisionError('Ancho/Rinde 0 para {}'.format(clave))
            
            rf = num(fila[12], 'rindeficha', clave)

            if rf:
                af = num(fila[13], 'anchoficha', clave)

                if not af:
                    raise ZeroDivisionError('anchoficha 0 para {}'.format(clave))

        t0 = time.perf_counter()
        particiones = crear_particiones(filas, lote)

        logging.info('TIEMPO | crear particiones | %.2f s', time.perf_counter()-t0)
        logging.info('Particiones SQL: %d (tamano objetivo: %d)', len(particiones), lote)
        # Importante: parametros de WHERE contienen los valores de las columnas
        # originales; no se altera el esquema de MDB.
        t0 = time.perf_counter()

        evento_inicio('Actualizar cantidades textiles')

        for numero, (prefijo, estimado) in enumerate(particiones, 1):
            condicion = ''.join(' AND m.[{}] = ?'.format(col) for col, _ in prefijo)
            params = [val for _, val in prefijo]
            escritura.execute(SQL_UPDATE_MASIVO + condicion, *params)
            total_esperado += estimado
            cn.commit()

            if numero % 250 == 0 or numero == len(particiones):
                logging.info('PROGRESO | grupos %d/%d | filas aprox. %d/%d | %.1fs',
                             numero, len(particiones), total_esperado, len(filas),
                             time.perf_counter() - inicio)

        evento_fin('Actualizar cantidades textiles', t0)
        evento_fin('Etapa 1/2 - Calcular cantidades textiles', t_etapa_cantidades)
        # Desglosamos esta etapa para localizar el coste real. En las pruebas
        # anteriores el bloque completo consumia 20-23 segundos, pero eso no
        # significa que las 153 eliminaciones sean la causa.
        t_etapa_h = time.perf_counter()
        evento_inicio('Etapa 2/2 - Depurar materiales sin catálogo')
        t0 = time.perf_counter()
        evento_inicio('Buscar materiales sin catálogo')
        huerfanos = lectura.execute(HUERFANOS).fetchall()
        evento_fin('Buscar materiales sin catálogo', t0)

        logging.info('TIEMPO | buscar huerfanos | %.2f s', time.perf_counter()-t0)
        logging.info('Materiales sin sub_material: %d', len(huerfanos))

        t0 = time.perf_counter()
        exportar_huerfanos(huerfanos, ruta_reporte)
        logging.info('TIEMPO | exportar CSV huerfanos | %.2f s', time.perf_counter()-t0)

        t0 = time.perf_counter()
        evento_inicio('Eliminar materiales sin catálogo')
        borrados = 0

        for i, fila in enumerate(huerfanos, 1):
            escritura.execute(BORRAR, *tuple(fila))
            borrados += max(0, escritura.rowcount)

            if i % lote == 0:
                cn.commit()

        evento_fin('Eliminar materiales sin catálogo', t0)
        evento_fin('Etapa 2/2 - Depurar materiales sin catálogo', t_etapa_h)

        t0 = time.perf_counter()
        escritura.execute('UPDATE [VerificacionRecalculo] SET '
                          '[Hora_Fin]=Time(), [Notificado]=False '
                          'WHERE [nro_operacion]=?', operacion)
        cn.commit()

        logging.info('TIEMPO | cerrar verificacion | %.2f s', time.perf_counter()-t0)
        logging.info('CALCULOS TERMINADOS EN COPIA | seleccionados=%d, eliminados=%d, duracion=%.1fs',
                     len(filas), borrados, time.perf_counter()-inicio)
        
    finally:
        lectura.close()
        escritura.close()


@tarea('Verificar MDB')
def comprobar_mdb(ruta, driver):
    """Verificacion rapida de apertura y lectura de las tablas esenciales."""
    inicio = time.perf_counter()

    if not ruta.is_file() or ruta.stat().st_size == 0:
        raise RuntimeError('MDB faltante o vacia: {}'.format(ruta))
    
    conexion = pyodbc.connect(
        'DRIVER={{{}}};DBQ={};READONLY=1;'.format(driver, ruta),
        autocommit=True
    )

    try:
        cursor = conexion.cursor()

        try:
            cursor.execute('SELECT TOP 1 [cod_material] FROM [materiales_necesarios]')
            cursor.fetchone()
            cursor.execute('SELECT TOP 1 [cod_material] FROM [sub_material]')
            cursor.fetchone()
        finally:
            cursor.close()

    finally:
        conexion.close()

    logging.info('MDB verificada (lectura basica): %s | %.2f s',
                 ruta, time.perf_counter()-inicio)


@tarea('Publicar base actualizada')
def publicar_resultado(base, temporal, driver):
    """Publica por cambios de nombre en lugar de copiar de nuevo el MDB.
     La base debe estar cerrada y sin usuarios concurrentes.

    1. Mueve la entrada al respaldo (sin copiar ~2 GB).
    2. Mueve el resultado de trabajo a la ruta de entrada.
    3. Verifica lectura basica; ante error devuelve el respaldo a la entrada.
    4. Elimina el respaldo solo al confirmar la publicacion.
    """
    respaldo = base.with_name(
        base.stem + time.strftime('%d%m%Y.%H%M')
        + '_' + uuid.uuid4().hex[:3] + '.mdb'
    )
    # El renombre falla si otro programa tiene el MDB abierto con bloqueo.
    # Importante: nunca se sobrescribe un archivo de respaldo preexistente.
    if respaldo.exists():
        raise FileExistsError('El respaldo ya existe: {}'.format(respaldo))

    entrada_movida = False
    
    try:
        os.rename(str(base), str(respaldo))
        entrada_movida = True
        logging.info('Base anterior apartada para recuperacion (sin copiar): %s', respaldo)

        os.rename(str(temporal), str(base))
        comprobar_mdb(base, driver)
        logging.info('PUBLICACION VALIDADA: MDB nueva instalada y legible')
    except Exception:
        logging.exception('ERROR durante publicacion: intentando recuperar la base anterior')

        if entrada_movida:
            
            try:
                # En Windows, os.replace devuelve la ruta original aunque
                # una version no valida ya haya sido colocada en ella.
                os.replace(str(respaldo), str(base))
                entrada_movida = False
                logging.error('RECUPERACION COMPLETADA: base anterior restaurada')
            except Exception:
                logging.exception('RECUPERACION AUTOMATICA FALLIDA. '
                                  'El respaldo se conserva en: %s', respaldo)
                raise RuntimeError('PUBLICACION FALLIDA; recuperar manualmente desde: {}'.format(respaldo))
        raise
    else:

        try:
            respaldo.unlink()
            logging.info('Respaldo temporal eliminado: %s', respaldo)
        except OSError:
            logging.warning('Publicacion exitosa pero no se pudo eliminar respaldo: %s', respaldo,
                            exc_info=True)



def limpiar_copia_temporal(temporal, intentos=6, espera=0.5):
    """Elimina SOLO la MDB temporal de esta ejecucion, con reintentos cortos."""
    ultimo_error = None
    for intento in range(1, intentos + 1):
        try:
            temporal.unlink()
        except FileNotFoundError:
            # Normal despues de publicar: temporal se renombro como base.
            return True
        except OSError as exc:
            ultimo_error = exc
            if intento < intentos:
                if intento == 1:
                    logging.warning('LIMPIEZA | Copia temporal no liberada; reintentando: %s', temporal)
                    # Libera posibles objetos pyodbc que ya no tengan referencias.
                    gc.collect()
                time.sleep(espera * intento)
                continue
            # Avisar en el log tecnico Y en la salida capturada por el panel.
            logging.error('LIMPIEZA INCOMPLETA | La MDB temporal permanece: %s | %s',
                          temporal, ultimo_error)
            logging.info('@T@ADVERTENCIA | Copia temporal no eliminada | %s', temporal)
            return False
        else:
            logging.info('LIMPIEZA OK | Copia temporal eliminada: %s', temporal)
            ldb = temporal.with_suffix('.ldb')
            if ldb.exists():
                logging.warning('LIMPIEZA | Archivo .ldb residual; verificar conexiones antes de borrarlo manualmente: %s', ldb)
            return True

    return False

def ejecutar(base, aplicar, usuario, lote, reporte, duplicados, revisar_duplicados=True):
    """Crea copia de trabajo, procesa y publica solamente cuando se usa --aplicar."""
    base = validar_base(base)

    if struct.calcsize('P') * 8 != 32:
        raise RuntimeError('Requiere Python de 32 bits para igualar el entorno Server 2008 R2')
    
    driver = driver_access()
    # El MDB de entrada nunca participa de los COMMIT por lotes.
    # Si falla un paso del recálculo, descartamos el MDB temporal completo.
    temporal = base.with_name(base.stem + '_recalculo_trabajo_' + uuid.uuid4().hex[:2] + '.mdb')
    cn = None

    try:
        t0 = time.perf_counter()

        shutil.copy2(str(base), str(temporal))
        logging.info('TIEMPO | copia de trabajo | %.2f s', time.perf_counter()-t0)
        logging.info('Base original: %s', base)
        logging.info('Copia temporal: %s', temporal)
        logging.info('ODBC: %s | lote=%d | modo=%s', driver, lote, 'APLICAR' if aplicar else 'PRUEBA')

        cn = pyodbc.connect('DRIVER={{{}}};DBQ={};'.format(driver, temporal), autocommit=False)
        procesar(cn, usuario, lote, reporte, duplicados, revisar_duplicados)
        cn.close()
        cn = None

        if aplicar:
            # Antes de publicar, garantizar que el MDB trabajado es consultable.
            comprobar_mdb(temporal, driver)
            t0 = time.perf_counter()
            publicar_resultado(base, temporal, driver)
            logging.info('TIEMPO | renombrar/publicar/validar | %.2f s', time.perf_counter()-t0)
        else:
            logging.info('PRUEBA COMPLETA: base de entrada intacta; se descarta copia temporal')

    finally:
        if cn is not None:
            try:
                cn.rollback()  # Solo revierte la transaccion actual en la copia.
            except Exception:
                logging.exception('Fallo al hacer rollback de MDB de trabajo')
            finally:
                # Intentar close() incluso si rollback() lanzo una excepcion.
                try:
                    cn.close()
                except Exception:
                    logging.exception('Fallo al cerrar conexion ODBC de MDB de trabajo')
                cn = None

        # Si una publicacion fallida dejo sin archivo la ruta original, NO
        # descartar la copia temporal: podria hacer falta para recuperacion.
        if not base.is_file():
            if temporal.is_file():
                logging.critical('RECUPERACION PENDIENTE | No existe la MDB de entrada. '
                                 'Conservar copia temporal: %s', temporal)
                logging.info('@T@ERROR | Recuperacion manual pendiente | %s', temporal)
        else:
            limpiar_copia_temporal(temporal)


def main():
    """Valida argumentos, configura registros y devuelve código de salida."""
    ap = argparse.ArgumentParser(description='RECALCULO Sonder boton 1 - lotes seguros sobre copia')
    ap.add_argument('--base', 
                    required=True, 
                    type=Path)
    
    ap.add_argument('--aplicar', 
                    action='store_true')
    
    ap.add_argument('--usuario', 
                    type=int, 
                    default=0)
    
    # El análisis de duplicados se omite por defecto para acelerar el Botón 1.
    # Las ejecuciones de auditoría pueden habilitarlo explícitamente.
    ap.add_argument('--sin-reporte-duplicados',
                    dest='sin_reporte_duplicados', action='store_true', default=True,
                    help='Omitir análisis de duplicados (comportamiento predeterminado)')
    
    ap.add_argument('--con-reporte-duplicados',
                    dest='sin_reporte_duplicados', action='store_false',
                    help='Ejecutar el barrido de duplicados y generar su CSV (opcional)')
    
    ap.add_argument('--lote', 
                    type=int, 
                    default=750)
    
    ap.add_argument('--reporte-huerfanos', 
                    type=Path, 
                    default=None,
                    help='Ruta del CSV de materiales sin correspondencia en sub_material')
    
    args = ap.parse_args()
    carpeta = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent

    # En distribucion ONEDIR cada EXE puede quedar en su propia subcarpeta.
    if getattr(sys, 'frozen', False) and carpeta.name == Path(sys.executable).stem:
        carpeta = carpeta.parent

    carpeta_logs = carpeta / 'logs'
    carpeta_logs.mkdir(parents=True, exist_ok=True)

    configurar_log_breve('Recalculo_Boton1.log')

    # Inicio y cierre UNICOS: incluyen copia, SQL, reportes y publicacion.
    # En el archivo .log se dejan separadores para distinguir ejecuciones.
    inicio_total = time.perf_counter()
    evento_inicio('Recalculo Botón 1')
    modo = 'APLICAR' if args.aplicar else 'PRUEBA (sin modificar la entrada)'

    logging.info('=' * 72)
    logging.info('INICIO DEL PROCESO | RECALCULO - BOTON 1')
    logging.info('Modo: %s | Lote: %d | Duplicados: %s',
                 modo, 
                 args.lote, 
                 'OMITIDOS' if args.sin_reporte_duplicados else 'REVISAR')
    logging.info('Base de entrada: %s', args.base)
    logging.info('Publicacion rapida: cambio de nombre; cerrar Access y otros procesos')
    logging.info('-' * 72)

    exito = False

    try:
        # Aunque se indique un nombre personalizado, todo CSV queda dentro de logs.
        nombre_reporte = args.reporte_huerfanos.name if args.reporte_huerfanos else 'Materiales_sin_sub_material.csv'

        if not nombre_reporte.lower().endswith('.csv'):
            raise ValueError('--reporte-huerfanos debe terminar en .csv')
        
        reporte = carpeta_logs / nombre_reporte
        duplicados = carpeta_logs / 'Duplicados_m2_materiales_necesarios.csv'
        ejecutar(args.base, 
                 args.aplicar,
                 args.usuario, 
                 args.lote, 
                 reporte, 
                 duplicados,
                 revisar_duplicados = not args.sin_reporte_duplicados)
        exito = True
        return 0
    
    except Exception:
        logging.exception('ERROR DEL PROCESO: revisar el detalle y el estado de recuperacion')
        return 1
    finally:
        duracion = time.perf_counter() - inicio_total
        logging.info('@T@%s | Recalculo Botón 1 | %.2f s', 'FIN' if exito else 'ERROR', duracion)

        logging.info('-' * 72)

        if exito:
            logging.info('FIN DEL PROCESO | ESTADO: EXITOSO | MODO: %s', modo)
        else:
            logging.error('FIN DEL PROCESO | ESTADO: ERROR | MODO: %s', modo)
            logging.error('Si hubo fallo durante la publicacion, revisar los mensajes de restauracion.')

        logging.info('DURACION TOTAL DEL PROCESO: %.2f segundos (%.2f minutos)',
                     duracion, duracion / 60)
        logging.info('=' * 72)
        logging.info('')

if __name__ == '__main__':
    sys.exit(main())
