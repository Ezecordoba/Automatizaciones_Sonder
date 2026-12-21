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
import functools
import re

MAX_KIB = 1980000
CAMPOS_PRENDA = ('cod_producto', 
                 'cod_modelo', 
                 'cod_tela', 
                 'cod_talle', 
                 'cod_color', 
                 'letra')

JOIN_PERIMETRO = ' AND '.join('[materiales_necesarios].[{0}] = [Perimetro_prendas].[{0}]'.format(c) for c in CAMPOS_PRENDA)

SQL_ACT_PERIMETRO_002 = '''
    UPDATE [materiales_necesarios] 
    INNER JOIN [Perimetro_prendas] 
        ON {join}
    SET 
        [materiales_necesarios].[cantidad] = [Perimetro_prendas].[cantidad]*0.0009,
        [materiales_necesarios].[fecha_carga]=Now()
    WHERE 
        [materiales_necesarios].[cod_material] = '002'
        AND [materiales_necesarios].[cod_sub_material]='002' 
'''.format(join=JOIN_PERIMETRO)
SQL_ACT_PERIMETRO_003 = '''
    UPDATE [materiales_necesarios] 
    INNER JOIN [Perimetro_prendas] 
        ON {join}
    SET    
        [materiales_necesarios].[cantidad] = [Perimetro_prendas].[cantidad]*0.0006,
        [materiales_necesarios].[fecha_carga]=Now()
    WHERE 
        [materiales_necesarios].[cod_material]='002'
        AND [materiales_necesarios].[cod_sub_material]='003' 
'''.format(join=JOIN_PERIMETRO)

SQL_INSERT_PREN = '''
    INSERT INTO [PrenPerimetroHilos]
        ([cod_producto],
        [cod_modelo],
        [cod_tela],
        [cod_talle],
        [cod_color],
        [letra])
    SELECT 
        [cod_producto],
        [cod_modelo],
        [cod_tela],
        [cod_talle],
        [cod_color],
        [letra]
    FROM [materiales_necesarios]
    WHERE 
        [cod_material]='038' 
        AND [cod_sub_material]>'001'
    GROUP BY 
        [cod_producto],
        [cod_modelo],
        [cod_tela],
        [cod_talle],
        [cod_color],
        [letra]
'''

SQL_GENERAR = '''
    INSERT INTO [materiales_necesarios]
        ([cod_producto],
        [cod_modelo],
        [cod_tela],
        [cod_talle],
        [cod_color],
        [letra],
        [cod_material],
        [cod_sub_material],
        [color],[cantidad],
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
        [anchovtc])
    SELECT 
        m.[cod_producto],
        m.[cod_modelo],
        m.[cod_tela],
        m.[cod_talle],
        m.[cod_color],
        m.[letra],
        h.[Cod_hilo],
        h.[sub_hilo],
        m.[color], 
        Sum(m.[cantidad]*h.[valor]),
        0,
        0,
        Now(),
        1,
        1,
        0,
        ' ',
        0,
        0,
        0,
        0,
        0
    FROM [materiales_necesarios] AS m 
    INNER JOIN [ConverHilos] AS h
        ON m.[cod_material] = h.[cod_mat] 
        AND m.[cod_sub_material] = h.[cod_sub]
    GROUP BY 
        m.[cod_producto],
        m.[cod_modelo],
        m.[cod_tela],
        m.[cod_talle],
        m.[cod_color],
        m.[letra],
        h.[Cod_hilo],
        h.[sub_hilo],
        m.[color]
'''

SQL_CARGAR_PRECIOS = '''
    INSERT INTO [UltimoPrecioMateria]
        ([cod_material],
        [cod_sub_material],
        [cod_color],
        [precio_2],
        [cod_proveedor],
        [fecha])
    SELECT 
        mc.[cod_material],
        mc.[cod_sub_material],
        mc.[cod_color],
        pp.[precio_2],  
        pp.[Proveedor],
        pp.[fecha]
    FROM [MaxContPrecio] AS mc 
    INNER JOIN [precio_prove] AS pp
        ON mc.[cod_material] = pp.[cod_material] 
        AND mc.[cod_sub_material] = pp.[cod_sub_material]
        AND mc.[cod_color] = pp.[cod_color] 
        AND mc.[MáxDecontador] = pp.[contador]
    WHERE mc.[cod_material] = '002' 
'''

JOIN_PREN = ' AND '.join('m.[{0}]=ph.[{0}]'.format(c) for c in CAMPOS_PRENDA)
SQL_ACT_PRECIOS = '''
    UPDATE ([UltimoPrecioMateria] AS up 
    INNER JOIN [materiales_necesarios] AS m
        ON up.[cod_material] = m.[cod_material]     
        AND up.[cod_sub_material] = m.[cod_sub_material]
        AND up.[cod_color]=m.[color]) 
    INNER JOIN [PrenPerimetroHilos] AS ph 
        ON {join}
    SET m.[ultimo_precio]=up.[precio_2]
'''.format(join=JOIN_PREN)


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

def directorio_logs():
    """Resuelve la carpeta común de registros de ejecución."""
    raiz = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
  
    if getattr(sys, 'frozen', False) and raiz.name == Path(sys.executable).stem:
        raiz = raiz.parent
  
    logs = raiz / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
  
    return logs


def validar_base(base):
    """Comprueba archivo MDB local, tamaño y entorno x86."""
    base = base.resolve()
    
    if not base.is_file() or base.suffix.lower() != '.mdb' or 'gesina' not in base.stem.lower():
        raise ValueError('Se necesita una copia local existente de gesinaN.mdb')
    
    
    if base.stat().st_size / 1024 > MAX_KIB:
        raise ValueError('MDB cercana/superior al limite de tamano')
    
    if struct.calcsize('P') * 8 != 32:
        raise RuntimeError('Se necesita Python de 32 bits (.venv_38_32)')
    
    return base


def driver_access():
    """Localiza el controlador ODBC de Access."""
    drivers = pyodbc.drivers()
    
    for candidato in ('Microsoft Access Driver (*.mdb)',
                      'Microsoft Access Driver (*.mdb, *.accdb)'):
    
        if candidato in drivers:
            return candidato
    
    raise RuntimeError('No se encontro ODBC Access de 32 bits: {}'.format(drivers))


def conectar(base, driver, readonly=False):
    """Abre conexión ODBC de lectura o escritura."""
    cadena = 'DRIVER={{{}}};DBQ={};'.format(driver, base)
    
    if readonly:
        cadena += 'READONLY=1;'
    
    return pyodbc.connect(cadena, autocommit=readonly)


def accion(cn, etiqueta, sql, params=()):
    """Ejecuta una consulta SQL y confirma o revierte su transacción."""
    t = time.perf_counter()
    evento_inicio(etiqueta)
    cur = cn.cursor()
    
    try:
        cur.execute(sql, *params)
        afectados = cur.rowcount
        cn.commit()  # transacciones pequenas sobre COPIA de trabajo
        evento_fin(etiqueta, t)
        logging.info('ETAPA | %s | %.2f s | afectados=%s',
                     etiqueta, time.perf_counter() - t, afectados)
        return afectados
    except Exception:
        cn.rollback()
        logging.exception('FALLO | %s', etiqueta)
        raise
    finally:
        cur.close()


# Borrado por conjuntos: misma condicion que los 68000 DELETE individuales del VB.
# Primero filtra las prendas de PrenPerimetroHilos; JOIN exacto por seis campos.
JOIN_BORRAR = ' AND '.join('m.[{0}]=ph.[{0}]'.format(c) for c in CAMPOS_PRENDA)
SQL_BORRAR_JOIN = ('''
    DELETE m.* FROM [materiales_necesarios] AS m 
    INNER JOIN [PrenPerimetroHilos] AS ph ON 
    ''' 
    + JOIN_BORRAR +
    "WHERE m.[cod_material]='002' ")


@tarea('Borrar materiales de hilo anteriores')
def borrar_hilos_por_conjuntos(cn, limite):
    """Borrado por conjuntos con particiones disjuntas y subdivisiones recursivas para evitar bloqueos Jet."""
    inicio = time.perf_counter()
    campos = CAMPOS_PRENDA
    consultas = [0]
    eliminadas = [0]
    subdivisiones = [0]

    def condicion(prefijo):
        """Construye un filtro SQL por campos existentes y sus parámetros."""
        partes, params = [], []
        
        for campo, valor in prefijo:
        
            if valor is None:
                partes.append('ph.[{}] IS NULL'.format(campo))
            else:
                partes.append('ph.[{}]=?'.format(campo))
                params.append(valor)
        
        return (' AND ' + ' AND '.join(partes) if partes else ''), params

    def visitar(prefijo, profundidad, cuenta=None):
        """Procesa recursivamente una partición SQL y subdivide cuando hace falta."""
        filtro, parametros = condicion(prefijo)
        intentar = (cuenta is not None and cuenta <= limite) or profundidad == len(campos)
        
        if intentar:
            cur = cn.cursor()
        
            try:
                cur.execute(SQL_BORRAR_JOIN + filtro, *parametros)
                n = cur.rowcount
                cn.commit()
                consultas[0] += 1
        
                if n >= 0:
                    eliminadas[0] += n
        
                if consultas[0] % 50 == 0:
                    logging.info('PROGRESO | borrado conjunto | consultas=%d | borradas=%d | %.1f s',
                                 consultas[0], eliminadas[0], time.perf_counter()-inicio)
        
                return
            except pyodbc.Error as exc:
                cn.rollback()
        
                if not es_error_bloqueos(exc) or profundidad >= len(campos):
                    raise
        
                logging.warning('Bloqueos al borrar %s; subdividiendo', prefijo)
            finally:
                cur.close()
       
        if profundidad >= len(campos):
            raise RuntimeError('No se puede subdividir mas el borrado: {}'.format(prefijo))
        campo = campos[profundidad]
        cur = cn.cursor()
       
        try:
            cur.execute('SELECT ph.[{0}], Count(*) FROM [PrenPerimetroHilos] AS ph '
                        'WHERE 1=1{1} GROUP BY ph.[{0}]'.format(campo, filtro), *parametros)
            grupos = [(valor, int(cantidad)) for valor, cantidad in cur.fetchall()]
       
        finally:
            cur.close()
        subdivisiones[0] += 1
       
        for valor, cantidad in grupos:
            # Igual que VB, la igualdad SQL no coincide con NULL en una clave.
       
            if valor is None:
                logging.warning('Clave NULL en PrenPerimetroHilos (%s); no se borran filas', campo)
                continue
       
            visitar(prefijo + ((campo, valor),), profundidad+1, cantidad)

    logging.info('ETAPA | borrar hilos por conjuntos | limite=%d', limite)
    visitar((), 0)
    logging.info('ETAPA | borrar hilos anteriores | %.2f s | consultas=%d | borradas=%d | subdivisiones=%d',
                 time.perf_counter()-inicio, consultas[0], eliminadas[0], subdivisiones[0])
    
    return eliminadas[0]


@tarea('Borrar materiales de hilo anteriores')
def eliminar_hilos_anteriores(cn, confirmar_cada):
    """Metodo historico para comparaciones de rendimiento y compatibilidad."""
    t = time.perf_counter()
    lector = cn.cursor()
    escritor = cn.cursor()
    sql = ("DELETE FROM [materiales_necesarios] WHERE [cod_material]='002' AND " +
           ' AND '.join('[{}]=?'.format(c) for c in CAMPOS_PRENDA))
    grupos = borradas = 0
    
    try:
        lector.execute('''
                    SELECT 
                        [cod_producto],
                        [cod_modelo],
                        [cod_tela],
                        [cod_talle],
                        [cod_color],
                        [letra] 
                    FROM [PrenPerimetroHilos]
                    ''')
        prendas = lector.fetchall()
        lector.close()
        lector = None
    
        for fila in prendas:
            valores = tuple(fila)
    
            if any(v is None for v in valores):
                continue
            escritor.execute(sql, *valores)
    
            if escritor.rowcount >= 0:
                borradas += escritor.rowcount
            grupos += 1
    
            if grupos % confirmar_cada == 0:
                cn.commit()
    
            if grupos % 2000 == 0:
                logging.info('PROGRESO | borrado individual | prendas=%d | borradas=%d | %.1f s',
                             grupos, borradas, time.perf_counter()-t)
    
        cn.commit()
    except Exception:
        cn.rollback()
        raise
    finally:
    
        if lector is not None:
            lector.close()
        escritor.close()
    
    logging.info('ETAPA | borrar hilos anteriores | %.2f s | prendas=%d | borradas=%d',
                 time.perf_counter()-t, grupos, borradas)
    
    return borradas


# Estas claves pertenecen al GROUP BY de SQL_GENERAR. Particionar por ellas
# conserva las SUMAS originales
CLAVES_GENERACION = ('cod_producto', 
                     'cod_modelo', 
                     'cod_tela',
                     'cod_talle', 
                     'cod_color', 
                     'letra', 
                     'color')

SQL_FUENTE_GENERACION = ('''
                        FROM [materiales_necesarios] AS m
                        INNER JOIN [ConverHilos] AS h 
                        ON m.[cod_material]=h.[cod_mat] 
                        AND m.[cod_sub_material]=h.[cod_sub]
                         ''')


def condicion_generacion(claves):
    """Construye las condiciones SQL de cada partición de generación."""
    condiciones, parametros = [], []
    for campo, valor in claves:
        if valor is None:
            condiciones.append('m.[{}] IS NULL'.format(campo))
        else:
            condiciones.append('m.[{}]=?'.format(campo))
            parametros.append(valor)
    return (' WHERE ' + ' AND '.join(condiciones) if condiciones else ''), parametros


def es_error_bloqueos(exc):
    """Reconoce errores de bloqueo Jet para subdividir una operación."""
    mensaje = str(exc).lower()
    return '-1033' in mensaje or 'maxlocksperfile' in mensaje or 'bloqueos de archivos compartidos' in mensaje


@tarea('Generar nuevos materiales de hilo')
def generar_hilos_particionado(cn, lote):
    """INSERT/SELECT agrupado con divisiones disjuntas y commits en copia temporal."""
    inicio = time.perf_counter()
    consultas = [0]
    insertadas = [0]
    subdivisiones = [0]
    # En la ultima posicion esta color, que tambien participa del GROUP BY.
    # Si una combinacion completa aun excede bloqueos, se subdivide por color y se repite el proceso.
    
    def visitar(prefijo, nivel, estimadas=None):
        """Procesa recursivamente una partición SQL y subdivide cuando hace falta."""
        condicion, parametros = condicion_generacion(prefijo)
    
        if estimadas is not None and estimadas <= lote:
            intentar = True
        else:
            intentar = (nivel == len(CLAVES_GENERACION))
    
        if intentar:
            cursor = cn.cursor()
    
            try:
                # SQL_GENERAR presenta GROUP BY en líneas separadas. El texto
                # original en una línea ya no existe: str.replace() dejaba la
                # consulta sin WHERE y enviaba parámetros sin marcadores '?'.
                # Se introduce la condición antes del primer GROUP BY, sin
                # cambiar los campos, cálculos ni agrupaciones de la consulta.
                sql_particion, reemplazos = re.subn(
                    r'\bGROUP\s+BY\b',
                    lambda coincidencia: condicion + ' ' + coincidencia.group(0),
                    SQL_GENERAR,
                    count=1,
                    flags=re.IGNORECASE,
                )
    
                if reemplazos != 1 or sql_particion.count('?') != len(parametros):
                    raise RuntimeError(
                        'No se pudo aplicar correctamente el filtro de generación de hilos '
                        '(marcadores SQL incompatibles con los parámetros)'
                    )
                cursor.execute(sql_particion, *parametros)
                afectadas = cursor.rowcount
                cn.commit()
                consultas[0] += 1
    
                if afectadas >= 0:
                    insertadas[0] += afectadas
    
                if consultas[0] % 100 == 0:
                    logging.info('PROGRESO | generar hilos | consultas=%d | insertadas=%d | %.1f s',
                                 consultas[0], insertadas[0], time.perf_counter()-inicio)
                return
    
            except pyodbc.Error as exc:
                cn.rollback()
                if not es_error_bloqueos(exc) or nivel >= len(CLAVES_GENERACION):
                    raise
                logging.warning('MaxLocksPerFile en grupo nivel=%d; subdividiendo %s', nivel, prefijo)
            finally:
                cursor.close()
  
        if nivel >= len(CLAVES_GENERACION):
            raise RuntimeError('No se puede subdividir mas la generacion: {}'.format(prefijo))
        campo = CLAVES_GENERACION[nivel]
        cursor = cn.cursor()
  
        try:
            cursor.execute('SELECT m.[{0}], Count(*) AS n {1}{2} GROUP BY m.[{0}]'.format(
                           campo, SQL_FUENTE_GENERACION, condicion), *parametros)
            grupos = [(valor, int(n)) for valor, n in cursor.fetchall()]
        finally:
            cursor.close()
        subdivisiones[0] += 1
  
        for valor, cantidad in grupos:
            visitar(prefijo + ((campo, valor),), nivel+1, cantidad)

    logging.info('ETAPA | generar nuevos hilos desde ConverHilos | lote objetivo=%d', lote)
    visitar((), 0, None)
    logging.info('ETAPA | generar nuevos hilos | %.2f s | consultas=%d | insertadas=%d | subdivisiones=%d',
                 time.perf_counter()-inicio, consultas[0], insertadas[0], subdivisiones[0])



# La actualizacion final de precios tambien requiere particionarse

CLAVES_PRECIO = CAMPOS_PRENDA


def condicion_precios(claves):
    """Arma filtros para actualizar los precios del hilo."""
    condiciones, parametros = [], []
    for campo, valor in claves:
        if valor is None:
            condiciones.append('ph.[{}] IS NULL'.format(campo))
        else:
            condiciones.append('ph.[{}]=?'.format(campo))
            parametros.append(valor)
    return (' WHERE ' + ' AND '.join(condiciones) if condiciones else ''), parametros


@tarea('Actualizar precios de hilos')
def actualizar_precios_particionado(cn, lote):
    """Divide el UPDATE de precios sin cambiar la relacion ni el SET del VB.

    lote mide registros de PrenPerimetroHilos, NO bloqueos ni filas afectadas
    """
    inicio = time.perf_counter()
    consultas = [0]
    afectadas = [0]
    subdivisiones = [0]

    def visitar(prefijo, nivel, estimadas=None):
        """Procesa recursivamente una partición SQL y subdivide cuando hace falta."""
        condicion, parametros = condicion_precios(prefijo)
        intentar = ((estimadas is not None and estimadas <= lote)
                    or nivel == len(CLAVES_PRECIO))
        if intentar:
            cursor = cn.cursor()
            try:
                cursor.execute(SQL_ACT_PRECIOS + condicion, *parametros)
                n = cursor.rowcount
                cn.commit()
                consultas[0] += 1
                if n >= 0:
                    afectadas[0] += n
                if consultas[0] % 100 == 0:
                    logging.info('PROGRESO | actualizar precios hilos | consultas=%d | afectados=%d | %.1f s',
                                 consultas[0], afectadas[0], time.perf_counter()-inicio)
                return
            except pyodbc.Error as exc:
                cn.rollback()
                if not es_error_bloqueos(exc) or nivel >= len(CLAVES_PRECIO):
                    raise
                logging.warning('MaxLocksPerFile al actualizar precios nivel=%d; subdividiendo %s',
                                nivel, prefijo)
            finally:
                cursor.close()
        
        if nivel >= len(CLAVES_PRECIO):
            raise RuntimeError('No se pueden subdividir mas los precios: {}'.format(prefijo))
        campo = CLAVES_PRECIO[nivel]
        cursor = cn.cursor()
        
        try:
            cursor.execute('SELECT ph.[{0}], Count(*) AS n FROM [PrenPerimetroHilos] AS ph{1} '
                           'GROUP BY ph.[{0}]'.format(campo, condicion), *parametros)
            grupos = [(valor, int(n)) for valor, n in cursor.fetchall()]
        finally:
            cursor.close()
        
        subdivisiones[0] += 1
        
        for valor, cantidad in grupos:
            visitar(prefijo + ((campo, valor),), nivel + 1, cantidad)

    logging.info('ETAPA | actualizar ultimo precio de hilos | lote objetivo=%d', lote)
    visitar((), 0, None)
    logging.info('ETAPA | actualizar ultimo precio de hilos | %.2f s | consultas=%d | afectados=%d | subdivisiones=%d',
                 time.perf_counter()-inicio, consultas[0], afectadas[0], subdivisiones[0])


@tarea('Cálculos de hilos')
def procesar(cn, usuario, confirmar_cada, lote_generacion, lote_precios, borrado, lote_borrado):
    """Ejecuta la secuencia original VB de recálculo de hilos sobre copia."""
    inicio = time.perf_counter()
    # Etapa 1: actualizar perímetros y reunir prendas a procesar.
    t_etapa = time.perf_counter()
    evento_inicio('Etapa 1/3 - Perímetros y prendas')
    # El Visual Basic inicia la auditoria ANTES del primer UPDATE.
    accion(cn, 'abrir auditoria',
           'INSERT INTO [VerificacionRecalculo] ([Tipo],[Fecha],[Hora_Ini],[Cod_Usuario]) '
           'VALUES (3,Date(),Time(),?)', (usuario,))
    cur = cn.cursor()
    
    try:
        cur.execute('SELECT MAX([nro_operacion]) FROM [VerificacionRecalculo] WHERE [Tipo]=3')
        nro = cur.fetchone()[0]
    finally:
        cur.close()
    
    if nro is None:
        raise RuntimeError('No se encontro auditoria del boton 3')
    
    accion(cn, 'actualizar cantidad hilo 002', SQL_ACT_PERIMETRO_002)
    accion(cn, 'actualizar cantidad hilo 003', SQL_ACT_PERIMETRO_003)
    accion(cn, 'vaciar PrenPerimetroHilos', 'DELETE FROM [PrenPerimetroHilos]')
    accion(cn, 'cargar PrenPerimetroHilos', SQL_INSERT_PREN)
    accion(cn, 'asignar letra asterisco', "UPDATE [PrenPerimetroHilos] SET [letra]='*'")
    evento_fin('Etapa 1/3 - Perímetros y prendas', t_etapa)
    # Etapa 2: renovar materiales de hilo, sin alterar las sumas del VB.
    t_etapa = time.perf_counter()
    evento_inicio('Etapa 2/3 - Reconstruir materiales de hilo')

    if borrado == 'conjuntos':
        borrar_hilos_por_conjuntos(cn, lote_borrado)
    else:
        eliminar_hilos_anteriores(cn, confirmar_cada)

    generar_hilos_particionado(cn, lote_generacion)
    evento_fin('Etapa 2/3 - Reconstruir materiales de hilo', t_etapa)
    # Etapa 3: actualizar catálogo y precio final de los materiales nuevos.
    t_etapa = time.perf_counter()
    evento_inicio('Etapa 3/3 - Actualizar precios de hilos')

    accion(cn, 
           'vaciar UltimoPrecioMateria', 
           'DELETE FROM [UltimoPrecioMateria]')
    
    accion(cn, 'cargar ultimo precio de hilos', SQL_CARGAR_PRECIOS)

    actualizar_precios_particionado(cn, lote_precios)

    accion(cn, 'cerrar auditoria',
           '''
           UPDATE [VerificacionRecalculo] 
           SET [Hora_Fin]=Time(),[Notificado]=False
           WHERE [nro_operacion]=?
           ''', 
           (nro,))
    
    evento_fin('Etapa 3/3 - Actualizar precios de hilos', t_etapa)

    logging.info('CALCULOS TERMINADOS EN COPIA | %.2f s', time.perf_counter() - inicio)


@tarea('Verificar MDB')
def validar_lectura(ruta, driver):
    """Comprueba tablas mínimas de la base resultante."""
    db = conectar(ruta, driver, readonly=True)
  
    try:
        cur = db.cursor()
  
        try:
  
            for tabla, columna in (('materiales_necesarios', 'cantidad'),
                                   ('PrenPerimetroHilos', 'cod_producto'),
                                   ('UltimoPrecioMateria', 'precio_2')):
                cur.execute('SELECT TOP 1 [{}] FROM [{}]'.format(columna, tabla))
                cur.fetchone()
  
        finally:
            cur.close()
  
    finally:
        db.close()


@tarea('Publicar base actualizada')
def publicar(base, temporal, driver):
    """Renombres con recuperacion; NO es una publicacion atomicamente indivisible."""
    respaldo = base.with_name(
        base.stem + time.strftime('%d%m%Y.%H%M')
        + '_' + uuid.uuid4().hex[:3] + '.mdb'
    )
    movida = False
 
    try:
        os.rename(str(base), str(respaldo))
        movida = True
        os.rename(str(temporal), str(base))
        validar_lectura(base, driver)
        logging.info('PUBLICACION EXITOSA | base legible')
    except Exception:
        logging.exception('Fallo al publicar; intentando restaurar base anterior')
 
        if movida:
 
            try:
                os.replace(str(respaldo), str(base))
                logging.error('RECUPERADA MDB anterior')
            except Exception:
                logging.exception('RECUPERACION FALLIDA | respaldo: %s', respaldo)
                raise RuntimeError('Restaurar manualmente {}'.format(respaldo))
        raise
    else:

        try:
            respaldo.unlink()
        except OSError:
            logging.warning('Respaldo conservado: %s', respaldo)


def ejecutar(base, aplicar, usuario, confirmar_cada, lote_generacion, lote_precios, borrado, lote_borrado):
    """Crea copia, procesa, valida y opcionalmente publica resultado."""
    base = validar_base(base)
    driver = driver_access()
    logging.info('Controlador ODBC: %s', driver)
    temporal = base.with_name(base.stem + '_boton3_trabajo_' + uuid.uuid4().hex[:8] + '.mdb')
    cn = None

    try:
        t = time.perf_counter()
        shutil.copy2(str(base), str(temporal))
        logging.info('TIEMPO | copia inicial | %.2f s', time.perf_counter() - t)
        cn = conectar(temporal, driver)
        procesar(cn, usuario, confirmar_cada, lote_generacion, lote_precios, borrado, lote_borrado)
        cn.close()
        cn = None
        validar_lectura(temporal, driver)

        if aplicar:
            publicar(base, temporal, driver)
        else:
            logging.info('PRUEBA EXITOSA | copia descartada; original sin cambios')

    finally:

        if cn is not None:

            try:
                cn.rollback()
                cn.close()
            except Exception:
                logging.exception('Error cerrando la conexion temporal')

        if temporal.exists():

            try:
                temporal.unlink()
            except OSError:
                logging.warning('No se pudo borrar temporal: %s', temporal)


def main():
    """Valida argumentos y organiza la ejecución y sus mensajes."""
    p = argparse.ArgumentParser(description='Sonder Recalculo - boton 3 Hilos (ODBC)')

    p.add_argument('--base', required=True, type=Path)

    p.add_argument('--aplicar', 
                   action='store_true', 
                   help='Publica resultado SOLO sobre copia descartable')

    p.add_argument('--usuario', type=int, default=0)

    p.add_argument('--confirmar-cada', 
                   type=int, 
                   default=250,
                   help='Confirmar cada N eliminaciones individuales (100 predeterminado)')

    p.add_argument('--lote-generacion', 
                   type=int, 
                   default=10000,
                   help='Filas estimadas maximas de origen por INSERT (4000 predeterminado)')

    p.add_argument('--lote-precios', 
                   type=int, 
                   default=10000,
                   help='Cantidad objetivo de claves de prenda por UPDATE de precios (250 predeterminado)')

    p.add_argument('--borrado', 
                   choices=['conjuntos', 'individual'], 
                   default='conjuntos',
                   help='Metodo de borrado; conjuntos es el optimizado')

    p.add_argument('--lote-borrado', 
                   type=int, 
                   default=10000,
                   help='Maximo objetivo de prendas por DELETE conjunto')

    a = p.parse_args()

    if a.lote_borrado < 1:
        p.error('--lote-borrado debe ser positivo')
    
    if a.lote_precios < 1:
        p.error('--lote-precios debe ser positivo')
    
    if a.lote_generacion < 1:
        p.error('--lote-generacion debe ser positivo')
    
    if not 1 <= a.confirmar_cada <= 1000:
        p.error('--confirmar-cada debe estar entre 1 y 1000')
    
    configurar_log_breve('Recalculo_Boton3.log')

    t = time.perf_counter()
    evento_inicio('Recalculo Botón 3')
    estado = 'ERROR'
    modo = 'APLICAR' if a.aplicar else 'PRUEBA'
    logging.info('=' * 72)
    logging.info('INICIO | RECALCULO - BOTON 3 (HILOS) ODBC | %s | Base: %s', modo, a.base)
    logging.info('CONFIGURACION | borrado=%s | lote_borrado=%d | lote_generacion=%d | lote_precios=%d',
                 a.borrado, 
                 a.lote_borrado, 
                 a.lote_generacion, 
                 a.lote_precios)
    
    try:
        ejecutar(a.base, a.aplicar, a.usuario, a.confirmar_cada, a.lote_generacion, a.lote_precios, a.borrado, a.lote_borrado)
        estado = 'EXITOSO'
        return 0
    except Exception:
        logging.exception('ERROR GENERAL | entrada no publicada')
        return 1
    finally:
        logging.info('@T@%s | Recalculo Botón 3 | %.2f s', 'FIN' if estado=='EXITOSO' else 'ERROR', time.perf_counter()-t)
        logging.info('=' * 72)


if __name__ == '__main__':
    sys.exit(main())
