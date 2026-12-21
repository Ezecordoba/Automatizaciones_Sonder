import argparse
import logging
import sys
from datetime import datetime, date, time
from pathlib import Path
from time import perf_counter

import math
from decimal import Decimal
import win32com.client
import pywintypes  # [COMPATIBILIDAD ACCESS 32 BITS] Error COM especifico.
from configuracion_sonder import leer_configuracion

# Rutas del ejecutable y el panel
CARPETA_PROGRAMA = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent

# [COMPATIBILIDAD ONEDIR] PyInstaller coloca cada .exe en su propia subcarpeta.
# Configuracion y logs siguen estando en la carpeta comun de distribucion.
if getattr(sys, "frozen", False) and CARPETA_PROGRAMA.name == Path(sys.executable).stem:
    CARPETA_PROGRAMA = CARPETA_PROGRAMA.parent

BASE_ACCESS = leer_configuracion(CARPETA_PROGRAMA).base_access

LOG = CARPETA_PROGRAMA / 'actualizacion_general.log'

# [COMPATIBILIDAD PYTHON 3.8.10] basicConfig(encoding=...) existe desde 3.9.
# Usar FileHandler(encoding="utf-8") para conservar el formato y la escritura UTF-8.
logging.basicConfig(handlers=[logging.FileHandler(LOG, encoding='utf-8')],
                    level=logging.INFO, format='%(asctime)s | %(levelname)s | %(message)s')

logger = logging.getLogger('actualizacion_tablas')

# Columnas para la transferencia de TMP_PEDIDOS_ENCABEZADO a PEDIDOS_ENCABEZADO.
CAMPOS_ENCABEZADO = ('nro_pedido nro_cliente fecha_pedido hora_pedido fecha_prevista forma_envio '
                     'condicion_venta vendedora observaciones cod_usuario fech_carga pedido_cerrado tipo_pedido').split()

# Columnas para la transferencia de TMP_PEDIDOS_STOCK a PEDIDOS_STOCK.
CAMPOS_STOCK = ('Nro_pedido cod_producto cod_modelo cod_tela cod_talle cod_color letra '
                'cantidad_pedido cantidad_existente_caja cantidad_faltante cantidad_entregado '
                'observaciones cant_fact tipo_pedido cod_usuario fecha_carga tipo_talles '
                'tipo_productos fecha_entrega').split()

# Clave comercial para identificar el artículo: producto, modelo, tela, talle y color (letra se agrega cuando corresponde)
CODIGOS = ('cod_producto', 'cod_modelo', 'cod_tela', 'cod_talle', 'cod_color')

# Constantes DAO (128 = abortar ante error; 4 = Snapshot; 2 = Dynaset editable).
DB_FAIL_ON_ERROR = 128
DB_OPEN_SNAPSHOT = 4
DB_OPEN_DYNASET = 2

# Las rutas de la base de datos, los achivos de Actu_Stock y Reloj estan en el archivo configuracion.ini

def conectar():
    '''Conexión a la base de datos'''
    # Validación previa: evita abrir una ruta inexistente antes de modificar la base.
    if not BASE_ACCESS.is_file():
        raise FileNotFoundError(f'No existe la base Access: {BASE_ACCESS}')
    
    # DAO (Access) es el mismo motor de base que se usa desde Visual Basic; no es SQL Server.
    # [COMPATIBILIDAD ACCESS 32 BITS - WINDOWS SERVER 2008 R2]
    # Usar DAO 12 si existe. Si no esta registrado, recurrir a DAO 3.6 (Jet 4.0).
    # El fallback NO cambia el orden de operaciones ni las consultas SQL.
    try:
        motor = win32com.client.Dispatch('DAO.DBEngine.120')
    except pywintypes.com_error:
        motor = win32com.client.Dispatch('DAO.DBEngine.36')
    espacio = motor.Workspaces(0)
    base = motor.OpenDatabase(str(BASE_ACCESS), False, False)

    return espacio, base

def literal_access(valor):
    """Convierte parámetros a literales Access para DAO.Database.Execute."""
    if valor is None:
        return 'NULL'
    
    if isinstance(valor, bool):
        return 'True' if valor else 'False'
    
    if isinstance(valor, datetime):
        return '#' + valor.strftime('%m/%d/%Y %H:%M:%S') + '#'
    
    if isinstance(valor, date):
        return '#' + valor.strftime('%m/%d/%Y') + '#'
    
    if isinstance(valor, time):
        return '#' + valor.strftime('%H:%M:%S') + '#'
    
    if isinstance(valor, str):
        return "'" + valor.replace("'", "''") + "'"
    
    if isinstance(valor, (int, float, Decimal)):

        if isinstance(valor, float) and not math.isfinite(valor):
            raise ValueError('Número no finito en parámetro SQL')
        
        return str(valor)
    
    raise TypeError(f'Tipo de parámetro no admitido: {type(valor).__name__}')

# Ayuda técnica que sustituye la concatenación de valores utilizada en consultas SQL del VB.
# Inserta los parámetros (?) como literales de Access, sin reemplazar signos ? escritos dentro de cadenas.

def preparar_sql(consulta, params=()):
    '''Sustituye '?' fuera de cadenas SQL; DAO no admite pyodbc placeholders.'''
    resultado = []
    entre_comillas = None
    indice = 0
    i = 0

    # Recorre la sentencia carácter a carácter, respetando los textos SQL entre comillas.
    while i < len(consulta):
        c = consulta[i]

        if entre_comillas:
            resultado.append(c)

            if c == entre_comillas:

                if i + 1 < len(consulta) and consulta[i+1] == c:
                    resultado.append(c)
                    i += 1

                else:
                    entre_comillas = None

        elif c in ("'", '"'):
            entre_comillas = c
            resultado.append(c)

        # Sustituye únicamente marcadores de parámetros; los valores se escapan en literal_access.
        elif c == '?':

            if indice >= len(params):
                raise ValueError('Faltan parámetros en consulta')
            resultado.append(literal_access(params[indice]))
            indice += 1

        else:
            resultado.append(c)
        i += 1

    if indice != len(params):
        raise ValueError('Sobran parámetros en consulta')
    
    return ''.join(resultado)

def cerrar(objeto):
    '''Cierra Recordsets/Database DAO, equivalente al cierre de objetos DAO en el VB.'''
    if objeto is not None:
        objeto.Close()

def sql(con, consulta, params=()):
    '''Ejecuta una consulta de acción DAO (DELETE, INSERT, UPDATE). DB_FAIL_ON_ERROR exige reportar fallos.'''
    con.Execute(preparar_sql(consulta, params), DB_FAIL_ON_ERROR)
    return int(con.RecordsAffected)

def filas(con, consulta, params=()):
    '''Lee los registros devueltos por SELECT en un Recordset de solo lectura (Snapshot).'''
    rs = con.OpenRecordset(preparar_sql(consulta, params), DB_OPEN_SNAPSHOT)
    try:
        resultados = []
        cantidad_campos = int(rs.Fields.Count)
        # Equivalente al Do While / MoveNext de un Recordset del VB: lee las filas hasta EOF.
        while not rs.EOF:
            resultados.append(tuple(rs.Fields(i).Value for i in range(cantidad_campos)))
            rs.MoveNext()
        return resultados
    finally:
        cerrar(rs)

def esc(nombre):
    '''Encierra nombres de tablas/campos en corchetes. Es solo una protección sintáctica'''
    return '[' + nombre.replace(']', ']]') + ']'

def paso(con, nombre, consulta, params=()):
    '''Ejecuta una operación y registra filas afectadas y duración.'''
    inicio = perf_counter()
    n = sql(con, consulta, params)

    logger.info('OK | %s | filas=%s | %.2fs', nombre, n, perf_counter()-inicio)

    print(f'  OK: {nombre} (filas: {n})')

def copiar_todo(con, origen, destino, columnas):
    '''Copia registros con INSERT INTO ... SELECT desde una tabla temporal a una definitiva.'''
    lista = ', '.join(map(esc, columnas))

    paso(con, 
         f'{origen} -> {destino}', 
         f'INSERT INTO {esc(destino)} ({lista}) SELECT {lista} FROM {esc(origen)}'
    )

# Reproduce la secuencia VB: agrupar faltantes por combinación de cinco códigos y actualizar stock.
# La suma corresponde a pedidos_stock.cantidad_faltante, diferenciada por tipo_pedido.
# El destino es stock_produccion y únicamente las filas con letra='*' reciben el total.

def actualizar_reservas(con, campo, tipos):
    """Equivalente al GROUP BY + UPDATE del Visual Basic, sin concatenar valores a SQL."""
    # El mismo procedimiento sirve a cant_pedidos (tipo 3) y cant_gabay (tipos 1 y 4).
    marcas = ','.join('?' for _ in tipos)

    consulta = f'''
            SELECT 
                {", ".join(map(esc, CODIGOS))}, Sum([cantidad_faltante]) AS total 
            FROM [pedidos_stock] 
            WHERE [cantidad_faltante] <> 0 
            AND [tipo_pedido] IN ({marcas}) 
            GROUP BY {", ".join(map(esc, CODIGOS))}
            '''

    inicio_grupos = perf_counter()

    # Total pendiente por combinación de códigos; no agrupa por letra.
    grupos = filas(con, consulta, tuple(tipos))

    filtro = ' AND '.join(f'{esc(col)} = ?' for col in CODIGOS)

    # Asigna la suma en el campo destino del stock.
    sentencia = f'''
                UPDATE [stock_produccion] 
                SET {esc(campo)} = ? 
                WHERE {filtro} AND [letra] = ?
                '''

    # Ejecuta un UPDATE por cada grupo obtenido
    for fila in grupos:
        *codigos, cantidad = fila
        sql(con, sentencia, (cantidad, *codigos, '*'))

    logger.info('%s: %d grupos procesados | %.2fs', 
                campo, 
                len(grupos), 
                perf_counter()-inicio_grupos)

# MÓDULO PEDIDOS DEL VISUAL BASIC: se aplican las consultas de limpieza, carga y recálculo.
# Se conserva su orden funcional: eliminar anteriores, importar, reservas, observaciones,
# conjuntos, encabezados fijos, tipos de producto/talle y limpieza de temporales.

def actualizar_pedidos(con):
    # Control añadido para evitar borrar pedidos definitivos cuando la tabla temporal de detalle está vacía.
    if not filas(con, 
                 'SELECT TOP 1 [Nro_pedido] FROM [TMP_PEDIDOS_STOCK]'):
        raise RuntimeError('TMP_PEDIDOS_STOCK está vacía; no se modificaron pedidos')
    
    # Borrar detalle previo de pedidos cuyo número supera 30000; los demás se conservan.
    paso(con, 
         'Borrar pedidos_stock > 30000',
         'DELETE FROM [pedidos_stock] WHERE [Nro_pedido] > 30000')
    
    # Borrar encabezados previos del mismo rango, antes de insertar los nuevos.
    paso(con, 
         'Borrar pedidos_encabezado > 30000',
         'DELETE FROM [pedidos_encabezado] WHERE [Nro_pedido] > 30000')
    
    # Insertar los encabezados preparados por la Etapa 1 en la tabla definitiva.
    copiar_todo(con, 'TMP_PEDIDOS_ENCABEZADO', 'pedidos_encabezado', CAMPOS_ENCABEZADO)
    
    # Insertar el detalle preparado por la Etapa 1 en pedidos_stock.
    copiar_todo(con, 'TMP_PEDIDOS_STOCK', 'pedidos_stock', CAMPOS_STOCK)

    # Poner a cero las reservas de pedidos antes de recalcularlas.
    paso(con, 
         'Reiniciar cant_pedidos', 
         'UPDATE [stock_produccion] SET [cant_pedidos] = 0 WHERE [cant_pedidos] <> 0 OR [cant_pedidos] IS NULL')
    
    # Sumar faltantes de tipo_pedido=3 y volcarlos a stock_produccion.cant_pedidos.
    actualizar_reservas(con, 'cant_pedidos', (3,))

    # Reiniciar la reserva asociada a los tipos de pedido 1 y 4.
    paso(con, 
         'Reiniciar cant_gabay', 
         'UPDATE [stock_produccion] SET [cant_gabay] = 0 WHERE [cant_gabay] <> 0 OR [cant_gabay] IS NULL')

    # Sumar faltantes de tipos 1 y 4, y actualizar stock_produccion.cant_gabay.
    actualizar_reservas(con, 'cant_gabay', (1, 4))

    # VB - cruzar por Nro_pedido las tablas Pedidos_Equipos_Presea y PEDIDOS_ENCABEZADO.
    paso(con, 
         'Observaciones de equipos',
         '''
         UPDATE [Pedidos_Equipos_Presea] 
         INNER JOIN [pedidos_encabezado] ON 
            [Pedidos_Equipos_Presea].[Nro_pedido] = [pedidos_encabezado].[nro_pedido]
         SET [Pedidos_Equipos_Presea].[observaciones] = [pedidos_encabezado].[observaciones]
         ''')
    
    # Construye la igualdad de producto/modelo/tela/talle/color/letra entre pedido y PRENDAS.
    union = ' AND '.join(f'[pedidos_stock].{esc(c)} = [PRENDAS].{esc(c)}' 
                         for c in (*CODIGOS, 'letra'))

    # si PRENDAS.formula = 'CONJ', insertar en pedidos_stock los componentes relacionados.
    # El enlace PRENDAS.cod_presea = PRENDAS_1.formula identifica las prendas del conjunto.
    paso(con, 'Desglosar conjuntos',
         f'''
         INSERT INTO [pedidos_stock] 
            ([nro_pedido], 
            [cod_producto], 
            [cod_modelo], 
            [cod_tela],
            [cod_talle], 
            [cod_color], 
            [cantidad_faltante], 
            [tipo_pedido], 
            [fecha_carga],
            [tipo_talles],
            [tipo_productos],
            [fecha_entrega])
         SELECT 
            [pedidos_stock].[Nro_pedido], 
            [PRENDAS_1].[cod_producto],
            [PRENDAS_1].[cod_modelo], 
            [PRENDAS_1].[cod_tela], 
            [PRENDAS_1].[cod_talle],
            [PRENDAS_1].[cod_color], 
            [pedidos_stock].[cantidad_faltante],
            [pedidos_stock].[tipo_pedido], 
            [pedidos_stock].[fecha_carga],
            [pedidos_stock].[tipo_talles], 
            [pedidos_stock].[tipo_productos],
            [pedidos_stock].[fecha_entrega]
         FROM ([pedidos_stock] INNER JOIN [PRENDAS] ON {union})
         LEFT JOIN [PRENDAS] AS [PRENDAS_1] ON 
            [PRENDAS].[cod_presea] = [PRENDAS_1].[formula]
         WHERE [pedidos_stock].[Nro_pedido] > 0 
               AND [PRENDAS].[formula] = ?
         ''', 
         ('CONJ',))
    
    # Después de crear los componentes, quitar del detalle la línea del conjunto original.
    paso(con, 'Eliminar filas originales de conjuntos',
         f'''
         DELETE [pedidos_stock].* 
         FROM [PRENDAS] 
         INNER JOIN [pedidos_stock] ON {union} 
         WHERE [pedidos_stock].[Nro_pedido] > 0 
            AND [PRENDAS].[formula] = ?
         ''', 
         ('CONJ',))
    
    # Asegurar encabezados especiales usados para planificación de telas, avíos y stock mínimo.
    # Las fechas de Python se expresan como date(año, mes, día); no cambiar el orden de mes/día.
    fijos = [(1100001414, date(2009, 1, 21), 'Para planificar telas de equipos'),
             (1100001436, date(2009, 2, 3), 'Para planificar avíos de equipos'),
             (1100001459, date(2009, 2, 12), 'Para reserva de stock mínimo')]
    
    # Si el encabezado fijo del tipo 3 ya existe no se duplica; si falta se inserta.
    for numero, fecha, observaciones in fijos:
        if not filas(con, 
                     '''
                     SELECT TOP 1 [nro_pedido] 
                     FROM [pedidos_encabezado]
                     WHERE [nro_pedido] = ? 
                           AND [tipo_pedido] = 3
                     ''', 
                     (numero,)):
            
            paso(con, 
                 f'Crear encabezado fijo {numero}',
                 '''
                 INSERT INTO [pedidos_encabezado]
                    ([fecha_pedido], 
                    [nro_pedido], 
                    [nro_cliente], 
                    [fecha_prevista],
                    [condicion_venta], 
                    [forma_envio], 
                    [observaciones], 
                    [vendedora],
                    [cod_usuario], 
                    [tipo_pedido]) 
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                 ''',
                 (fecha, numero, 30, fecha, 0, 0, observaciones, 0, 0, 3))
            
    # Clave de unión entre stock_produccion y pedidos_stock, incluyendo 'letra'.
    union_stock = ' AND '.join(f'[stock_produccion].{esc(c)} = [pedidos_stock].{esc(c)}'
                               for c in (*CODIGOS, 'letra'))
    
    # Copiar clasificaciones vigentes de stock_produccion al detalle de pedidos solo cuando los valores son diferentes según el filtro SQL (los NULL siguen la semántica Access).
    for campo in ('tipo_productos', 'tipo_talles'):
        paso(con, f'Sincronizar {campo}',
             f'''
             UPDATE [stock_produccion] 
             INNER JOIN [pedidos_stock] ON {union_stock}
             SET [pedidos_stock].{esc(campo)} = [stock_produccion].{esc(campo)}
             WHERE [stock_produccion].{esc(campo)} <> [pedidos_stock].{esc(campo)}
            ''')
        
    # Limpiar temporales dentro de la MISMA transacción.
    # Limpieza posterior al recálculo: vacía la temporal de detalle dentro de la transacción.
    paso(con, 
         'Vaciar TMP_PEDIDOS_STOCK', 
         'DELETE FROM [TMP_PEDIDOS_STOCK]')
    
    # Limpieza posterior al recálculo: vacía la temporal de encabezados dentro de la transacción.
    paso(con, 
         'Vaciar TMP_PEDIDOS_ENCABEZADO', 
         'DELETE FROM [TMP_PEDIDOS_ENCABEZADO]')


# Campos que el VB recalcula a partir de los distintos depósitos; primero se ponen todos a cero.
STOCK_CAMPOS = ('cant_show cant_consignacion cant_segunda cant_sanchez cant_gonzales '
                'cant_sannicolas cant_simposio cant_bsas cant_clidesp cant_bs cant_reserva '
                'coleccion cant_pinamar cant_ouletclub cant_merchand cant_segarriba '
                'cant_ouletdep cant_publicidad cant_equipos cant_equimay').split()

# El Visual Basic asigna cant_simposio dos veces (depósitos 2 y 3): conservar orden exacto.
# Relación depósito -> columna del stock de Visual Basic.
STOCK_MAPA = [(21002,'cant_show'), 
              (21060,'cant_reserva'), 
              (35000,'cant_equipos'),
              (35003,'cant_publicidad'), 
              (35001,'cant_equimay'), 
              (20001,'coleccion'),
              (4,'cant_ouletdep'), 
              (3,'cant_segarriba'), 
              (21,'cant_merchand'),
              (20000,'cant_clidesp'), 
              (15,'cant_bs'), 
              (33,'cant_consignacion'),
              (22,'cant_gonzales'), 
              (20,'cant_sanchez'), 
              (28,'cant_segunda'),
              (21000,'cant_pinamar'), 
              (2,'cant_simposio'), 
              (3,'cant_simposio'),
              (14,'cant_sannicolas'), 
              (13,'cant_bsas')
        ]

# MÓDULO STOCK DEL VISUAL BASIC: reinicia cantidades y las reconstruye por depósito.
# Toma stockshow (Etapa 1), cruza códigos de barra y asigna la cantidad al campo destino.

def actualizar_stock(con):
    # Dejar en cero todos los campos de stock por destino, antes de recibir nuevos totales.
    paso(con, 
         'Reiniciar columnas de stock',
         'UPDATE [stock_produccion] SET ' 
         + 
         ', '.join(f'{esc(c)} = 0' for c in STOCK_CAMPOS))
    
    # Unir stockshow con cod_barra y stock_produccion mediante los códigos del artículo.
    # stockshow.campo1 identifica el código de barras; cod_barra separa sus componentes.
    clausula = '''
               ([stockshow] INNER JOIN [cod_barra] ON [stockshow].[campo1] = [cod_barra].[nro_barra5]) 
                INNER JOIN [stock_produccion] ON 
                    [cod_barra].[nro_barra4] = [stock_produccion].[cod_color] AND 
                    [cod_barra].[nro_barra3] = [stock_produccion].[cod_talle] AND
                    [cod_barra].[nro_barra2] = [stock_produccion].[cod_tela] AND
                    [cod_barra].[nro_barra1] = [stock_produccion].[cod_modelo] AND
                    [cod_barra].[nro_barra] = [stock_produccion].[cod_producto]
               '''
    
    # Ejecutar las actualizaciones por depósito en el mismo orden del mapa.
    # Asigna stockshow.campo4 a la columna del destino indicado por stockshow.campo3.
    for deposito, campo in STOCK_MAPA:
        paso(con, 
             f'{campo} desde depósito {deposito}',
             f'''
             UPDATE {clausula} 
             SET [stock_produccion].{esc(campo)} = [stockshow].[campo4] 
             WHERE [stockshow].[campo3] = ?
             ''', 
             (deposito,))

    # Limpia la tabla temporal de stockshow tras distribuir las cantidades.
    paso(con, 
         'Vaciar stockshow', 
         'DELETE FROM [stockshow]')

# MÓDULO MATERIA PRIMA DEL VISUAL BASIC: recálculo de cantidades pendientes sobre stock_materiaprima a partir de los registros de pendientes.

def actualizar_materia_prima(con):
    # Primera pasada: pendiente para todos los registros.
    # Segunda pasada: pendiente_equipos únicamente para filas pendientes.tipo='EQU'.
    for destino, filtro, params in [('pendiente', '', ()),
                                   ('pendiente_equipos', ' WHERE [tipo] = ?', ('EQU',))]:
        # Poner a cero el campo que va a recalcularse en stock_materiaprima.
        paso(con, 
             f'Reiniciar {destino}',
             f'''
             UPDATE [stock_materiaprima] 
             SET {esc(destino)} = 0
             WHERE {esc(destino)} <> 0 OR 
                   {esc(destino)} IS NULL
             ''')
        
        inicio_grupos = perf_counter()
        
        # Agrupar por materia, subcódigo y color; calcular la cantidad pendiente: cantidad - cant_recibida - cant_cancelada.
        grupos = filas(con,
                     '''
                     SELECT 
                        [cod_mat], 
                        [cod_sub], 
                        [cod_color],
                        Sum([cantidad] - [cant_recibida] - [cant_cancelada]) AS total 
                     FROM [pendientes]'''
                     + filtro +
                     ' GROUP BY [cod_mat], [cod_sub], [cod_color]', 
                     params)
        
        # Recorre cada combinación resumida, como el procesamiento de resultados del VB.
        for mat, sub, color, total in grupos:
            # Omite grupos sin suma válida (NULL en Access).
            if total is None:
                continue

            # Localizar la partida máxima disponible para esa materia/subcódigo/color.
            # Python hace esta búsqueda por separado antes del UPDATE para compatibilidad DAO.
            maximos = filas(con,
                '''
                SELECT Max([partida]) 
                FROM [stock_materiaprima]
                WHERE [cod_materia] = ? AND 
                      [cod_sub] = ? AND 
                      [cod_color] = ?
                ''',
                (mat, sub, color))
            
            partida = maximos[0][0] if maximos else None

            # Si no hay partida coincidente, no se modifica ninguna fila de stock_materiaprima.
            if partida is None:
                continue

            # Guardar en la partida máxima el pendiente calculado, redondeado a cuatro decimales.
            sql(con, 
                f'''
                UPDATE [stock_materiaprima] 
                SET {esc(destino)} = ?
                WHERE [cod_materia] = ? AND 
                      [cod_sub] = ? AND 
                      [cod_color] = ? AND 
                      [partida] = ?
                ''',
                (round(total, 4), mat, sub, color, partida)
            )
            
        logger.info('%s | grupos=%d | %.2fs', 
                    destino, len(grupos), 
                    perf_counter()-inicio_grupos
                )
        
        print(f'  OK: {destino}, {len(grupos)} grupos')

# MÓDULO PRODUCCIÓN DEL VISUAL BASIC: imputa un número de pedido a movimientos de taller.
# Busca registros de movi_taller compatibles con cada fila de Recep_Pedi y actualiza su campo pedido.

def actualizar_pedidos_produccion(con):
    """Reproduce el recorrido del Visual Basic mediante DAO.Recordset editable."""
    # Las columnas de Recep_Pedi especifican artículo, fecha, cantidad requerida y pedido a imputar.
    campos = (*CODIGOS, 'fecha', 'cant', 'pedido')

    # Recuperar Recep_Pedi en el orden indicado (fecha, códigos, cantidad).
    # El orden es importante porque un movimiento se puede asignar a un pedido y deja de cumplir pedido = 0.
    pedidos = filas(con, 
                    'SELECT ' 
                    + 
                    ', '.join(map(esc, campos)) 
                    + 
                    ''' 
                    FROM [Recep_Pedi]
                    ORDER BY [fecha], 
                             [cod_producto], 
                             [cod_modelo], 
                             [cod_tela],
                             [cod_talle], 
                             [cod_color], 
                             [cant]
                    ''')
    
    actualizados = 0
    pendientes_sin_movimientos = 0
    consultas_evitas = 0
    # Optimización frente al VB: memoria temporal de búsquedas sin resultados para evitar consultas repetidas.
    claves_sin_movimientos = set()

    # Procesar cada fila de Recep_Pedi e intentar imputar movimientos hasta cubrir cant.
    for pedido in pedidos:
        *codigos, fecha, cantidad_requerida, nro_pedido = pedido

        # No imputar cantidades vacías o no positivas.
        if cantidad_requerida is None or cantidad_requerida <= 0:
            continue

        # Control preventivo de Python: un pedido NULL impide una imputación consistente.
        if nro_pedido is None:
            raise RuntimeError('Recep_Pedi contiene pedido NULL; se detuvo imputación')
        
        clave = (fecha, *codigos)

        # Si una búsqueda idéntica ya falló, no repetir el SELECT a movi_taller.
        if clave in claves_sin_movimientos:
            pendientes_sin_movimientos += 1
            consultas_evitas += 1
            continue

        filtro = ' AND '.join(f'{esc(c)} = ?' for c in CODIGOS)

        # Buscar movimientos del depósito de entrada 4, misma fecha y cinco códigos,
        # con pedido = 0 (sin imputar); ORDER BY cantidad conserva el criterio de selección.
        consulta = preparar_sql('''
                                SELECT * 
                                FROM [movi_taller] 
                                WHERE [depositoin] = 4 
                                      AND [fecha] = ? 
                                      AND
                                ''' 
                                + filtro + 
                                '''
                                AND [pedido] = 0 
                                ORDER BY [cantidad]
                                ''',
                                (fecha, *codigos))
        
        # Abrir un Recordset editable (Dynaset) para modificar movi_taller directamente.
        rs = con.OpenRecordset(consulta, DB_OPEN_DYNASET)

        try:
            restante = cantidad_requerida

            # Si no se encuentra ningún movimiento, registrar la clave como sin coincidencias.
            if rs.EOF:
                pendientes_sin_movimientos += 1
                claves_sin_movimientos.add(clave)

            # Recorrer movimientos disponibles hasta cubrir la cantidad o llegar a EOF.
            while restante > 0 and not rs.EOF:
                cantidad_mov = rs.Fields('cantidad').Value
                # Equivalentes de Recordset.Edit / asignar campo pedido / Recordset.Update.
                rs.Edit()
                rs.Fields('pedido').Value = nro_pedido
                rs.Update()
                actualizados += 1

                # Descontar cantidad positiva del movimiento para saber cuánto falta imputar.
                if cantidad_mov is not None and cantidad_mov > 0:
                    restante -= cantidad_mov

                # Si todavía falta cantidad, avanzar al siguiente movimiento con MoveNext.
                if restante > 0:
                    rs.MoveNext()
        finally:
            cerrar(rs)

    logger.info('Movimientos imputados: %d | pedidos sin movimientos=%d | consultas evitadas=%d',
                actualizados, pendientes_sin_movimientos, consultas_evitas)
    
    print(f'  OK: {actualizados} movimientos imputados')

    # Se vacía solamente después de recorrer la tabla, dentro de la transacción.
    paso(con, 
         'Vaciar Recep_Pedi', 
         'DELETE FROM [Recep_Pedi]')

# Tabla de funciones
PROCESOS = {'pedidos': actualizar_pedidos, 'stock': actualizar_stock,
            'materia_prima': actualizar_materia_prima,
            'produccion': actualizar_pedidos_produccion}

# Control de ejecución
def ejecutar(modulos, confirmar=False):
    inicio = perf_counter()
    espacio = None
    con = None
    transaccion = False
    estado = 'ERROR'

    logger.info('========== GENERAL | ETAPA 2 | INICIO | MODULOS=%s ==========', ','.join(modulos))

    print('Base Access:', BASE_ACCESS)

    print('Modo:', 'CONFIRMAR' if confirmar else 'PRUEBA (ROLLBACK)')

    try:
        espacio, con = conectar()
        # Inicia transacción DAO: los pasos comparten una unidad de trabajo, equivalente a ejecutar el bloque de actualización VB como conjunto.
        espacio.BeginTrans()
        transaccion = True

        # Despacha cada módulo en la secuencia definida; la versión General utiliza varios módulos.
        for nombre in modulos:
            inicio_modulo = perf_counter()
            print('\nEjecutando módulo:', nombre)
            logger.info('INICIO MODULO | %s', nombre)
            PROCESOS[nombre](con)
            logger.info('FIN MODULO | %s | %.2fs', nombre, perf_counter()-inicio_modulo)

        # --confirmar permite persistir los cambios; es la ejecución real que solicita el panel.
        if confirmar:
            # COMMIT hace definitivas las modificaciones en gesinaN.mdb.
            espacio.CommitTrans()
            transaccion = False
            estado = 'COMMIT'

        else:
            # Modo prueba: revierte todas las modificaciones de la transacción actual.
            espacio.Rollback()
            transaccion = False
            estado = 'PRUEBA / ROLLBACK'

        logger.info('========== GENERAL | ETAPA 2 | FIN | %s | %.2fs ==========',
                    estado, perf_counter()-inicio)
        
        print('Resultado:', estado)

        return 0
    
    # Si algún paso falla, se registra el error y se intenta deshacer lo pendiente.
    except Exception:
        logger.exception('ERROR | GENERAL | ETAPA 2')

        if transaccion and espacio is not None:

            try:
                # Modo prueba: revierte todas las modificaciones de la transacción actual.
                espacio.Rollback()
                transaccion = False
                logger.warning('ROLLBACK GENERAL ETAPA 2')
            # Si algún paso falla, se registra el error y se intenta deshacer lo pendiente.
            except Exception:
                logger.exception('FALLO ROLLBACK GENERAL ETAPA 2')

        logger.error('========== GENERAL | ETAPA 2 | FIN | ERROR ==========')

        print('ERROR (revisar log):', LOG)
        return 1
    
    finally:

        # Cierre de Database DAO, tanto en ejecución exitosa como fallida.
        if con is not None:

            try:
                cerrar(con)
            # Si algún paso falla, se registra el error y se intenta deshacer lo pendiente.
            except Exception:
                logger.exception('ERROR cerrando DAO.Database')

        print(f'Duración: {perf_counter()-inicio:.2f} s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Actualiza tablas Access y vacía temporales al confirmar')

    parser.add_argument('--modulos', nargs='+', choices=[*PROCESOS, 'todos'],
                        default=['todos'], help='Módulos a ejecutar en orden')
    
    parser.add_argument('--confirmar', action='store_true',
                        help='Confirmar los cambios; si se omite ejecuta modo prueba con rollback')
    
    args = parser.parse_args()

    nombres = list(PROCESOS) if 'todos' in args.modulos else args.modulos
    
    sys.exit(ejecutar(nombres, confirmar=args.confirmar))
