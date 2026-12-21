# -*- coding: utf-8 -*-
"""Auditoría externa de las importaciones en una segunda base Access.

Cada lote guarda el estado previo y las acciones previstas antes de modificar
la MDB principal. Los estados PREPARADO/REVISION deben conciliarse antes de
continuar. La auditoría no reemplaza la transacción de la MDB principal."""
import uuid
from datetime import datetime
from pathlib import Path

from access_operaciones import abrir_access, lista_diccionario, _d

# Tablas nuevas en MDB AUDITORIA; no crean nada en la MDB productiva.
ESQUEMA = (
    ('auditoria_lotes', """
        CREATE TABLE [auditoria_lotes] (
            [id_lote] COUNTER CONSTRAINT [pk_lotes] PRIMARY KEY,
            [ejecucion_id] TEXT(36),
            [cod_producto] TEXT(3),
            [cod_modelo] TEXT(2),
            [cod_tela] TEXT(2),
            [cod_color] TEXT(2),
            [estado] TEXT(16),
            [fecha_inicio] DATETIME,
            [fecha_fin] DATETIME,
            [cantidad_operaciones] LONG,
            [cantidad_snapshot] LONG,
            [detalle] MEMO
        )
        """),
    ('auditoria_estructura', """
        CREATE TABLE [auditoria_estructura] (
            [id_lote] LONG,
            [accion] TEXT(10),
            [cod_producto] TEXT(3),
            [cod_modelo] TEXT(2),
            [cod_tela] TEXT(2),
            [cod_talle] TEXT(3),
            [cod_color] TEXT(2),
            [letra] TEXT(5),
            [cod_material] TEXT(3),
            [cod_sub_material] TEXT(3),
            [color] TEXT(3),
            [cantidad] DOUBLE,
            [ultimo_precio] DOUBLE,
            [cod_usuario] LONG,
            [fecha_carga] DATETIME,
            [total_muestra] DOUBLE,
            [total_cargado] DOUBLE,
            [completo] LONG,
            [observaciones] MEMO,
            [desperdicio] DOUBLE,
            [tipo] LONG,
            [m2] DOUBLE,
            [cantmoldes] DOUBLE,
            [metrolineal] DOUBLE,
            [anchovtc] DOUBLE,
            [AnchoUtil] DOUBLE,
            [archivo] TEXT(255),
            [hoja] TEXT(100),
            [fila_excel] LONG
        )
        """),
    ('auditoria_estructura1', """
        CREATE TABLE [auditoria_estructura1] (
            [id_lote] LONG,
            [cod_producto] TEXT(3),
            [cod_modelo] TEXT(2),
            [cod_tela] TEXT(2),
            [cod_talle] TEXT(3),
            [cod_color] TEXT(2),
            [letra] TEXT(5),
            [cod_material] TEXT(3),
            [cod_sub_material] TEXT(3),
            [color] TEXT(3),
            [cantidad] DOUBLE,
            [ultimo_precio] DOUBLE,
            [cod_usuario] LONG,
            [fecha_carga] DATETIME,
            [total_muestra] DOUBLE,
            [total_cargado] DOUBLE,
            [completo] LONG,
            [observaciones] MEMO,
            [desperdicio] DOUBLE,
            [tipo] LONG,
            [m2] DOUBLE,
            [hora] DATETIME,
            [AnchoUtil] DOUBLE,
            [cantmoldes] DOUBLE,
            [metrolineal] DOUBLE,
            [anchovtc] DOUBLE
        )
        """),
)

INDICES = (
    """
        CREATE INDEX [idx_lote_operacion]
        ON [auditoria_estructura] ([id_lote])
        """,
    """
        CREATE INDEX [idx_lote_snapshot]
        ON [auditoria_estructura1] ([id_lote])
        """,
    """
        CREATE INDEX [idx_estado_lote]
        ON [auditoria_lotes] ([estado])
        """,
)


# -- CICLO DE VIDA DE LA MDB DE AUDITORÍA --
def crear_mdb_vacia(ruta, driver):
    """Intenta crear una MDB Jet mediante el instalador ODBC (solo Windows).

    Si el driver no ofrece CREATE_DB, crear una MDB en blanco con Access
    y volver a ejecutar este inicializador. Nunca sobreescribe una MDB.
    """
    import sys
    if sys.platform != 'win32':
        raise RuntimeError('Creacion de MDB disponible solo en Windows')
    import ctypes
    ruta = Path(ruta)
    if ruta.exists():
        raise FileExistsError('La MDB ya existe y no se sobrescribira: {}'.format(ruta))
    if not ruta.parent.is_dir():
        raise RuntimeError('La carpeta de destino no existe: {}'.format(ruta.parent))
    # Windows ODBC Installer: SQLConfigDataSourceW(ODBC_ADD_DSN=1).
    # El atributo CREATE_DB permite crear un MDB en blanco con el driver Jet.
    funcion = ctypes.windll.odbccp32.SQLConfigDataSourceW
    funcion.argtypes = [ctypes.c_void_p, ctypes.c_ushort,
                         ctypes.c_wchar_p, ctypes.c_wchar_p]
    funcion.restype = ctypes.c_int
    # El instalador de Access exige COMILLAS si hay espacios en la ruta.
    # Evita fallos en ubicaciones como C:\Users\...\Mis documentos\....
    nombre = str(ruta)
    if ' ' in nombre:
        nombre = '"{}"'.format(nombre)
    atributos = 'CREATE_DB={} General\0\0'.format(nombre)
    if not funcion(None, 1, driver, atributos) or not ruta.is_file():
        raise RuntimeError('El controlador ODBC {} no pudo crear automaticamente '
                           'la MDB de auditoria en {}. Verificar permisos de '
                           'escritura, controlador ODBC de 32 bits y ruta. '
                           'No se modifico la MDB principal.'.format(driver, ruta))


def tablas_presentes(conexion):
    """Lista los nombres de tablas de usuario de la MDB de auditoría."""
    return {str(x.table_name).lower() for x in conexion.cursor().tables(tableType='TABLE')}


def inicializar_esquema(conexion):
    """Crea tablas e índices en una MDB de auditoría completamente vacía.

    Si ya existe el esquema lo verifica; ante un esquema parcial o incompatible,
    interrumpe el proceso sin borrar tablas existentes."""
    cursor = conexion.cursor()
    presentes = tablas_presentes(conexion)
    if presentes and any(nombre not in presentes for nombre, _ in ESQUEMA):
        raise RuntimeError('La MDB de auditoria contiene tablas ajenas o esta incompleta. '
                           'No se altera automaticamente una MDB parcialmente inicializada. '
                           'Usar una MDB nueva y vacia.')
    if presentes and all(nombre in presentes for nombre, _ in ESQUEMA):
        verificar_esquema(conexion)
        return False
    try:
        for _, sql in ESQUEMA:
            cursor.execute(sql)
        for sql in INDICES:
            cursor.execute(sql)
        conexion.commit()
    except Exception:
        conexion.rollback()
        raise RuntimeError('Error al inicializar tablas de auditoria. '
                           'Descartar la MDB de auditoria parcialmente creada '
                           'y volver a crear una nueva MDB vacia.')
    verificar_esquema(conexion)
    return True


def verificar_esquema(conexion):
    """Valida la presencia de las tablas y columnas mínimas de auditoría."""
    presentes = tablas_presentes(conexion)
    faltantes = [nombre for nombre, _ in ESQUEMA if nombre not in presentes]
    if faltantes:
        raise RuntimeError('Faltan tablas en MDB auditoria: {}'.format(', '.join(faltantes)))
    # Verificar algunas columnas que diferencian v2 de posibles tablas VB copiadas.
    requeridas = {
        'auditoria_lotes': {'id_lote', 'estado', 'cantidad_operaciones'},
        'auditoria_estructura': {'id_lote', 'accion', 'archivo', 'fila_excel'},
        'auditoria_estructura1': {'id_lote', 'tipo', 'anchovtc'},
    }
    cursor = conexion.cursor()
    for nombre, columnas in requeridas.items():
        existentes = {str(x.column_name).lower() for x in cursor.columns(table=nombre)}
        if not {c.lower() for c in columnas}.issubset(existentes):
            raise RuntimeError('La tabla {} no tiene el esquema esperado de v2'.format(nombre))


def abrir_auditoria(ruta, driver):
    """Abre y valida una MDB de auditoría existente; cierra la conexión si falla."""
    con = abrir_access(ruta, driver)
    try:
        verificar_esquema(con)
        return con
    except Exception:
        con.close()
        raise


def asegurar_auditoria(ruta, driver, ruta_principal=None, log=lambda msg: None):
    """Abre una MDB de auditoria existente o crea y prepara una nueva.

    Retorna (conexion, estado). Nunca reemplaza un archivo preexistente.
    Los estados son CREADA, INICIALIZADA (MDB vacia) y REUTILIZADA.
    NO llamar durante Simular: esta funcion puede crear carpetas, MDB y tablas.
    """
    if not ruta or not str(ruta).strip():
        raise ValueError('Falta ACCESS.ruta_mdb_auditoria en configuracion.ini')
    destino = Path(str(ruta)).expanduser().resolve()
    if destino.suffix.lower() != '.mdb':
        raise ValueError('La ruta de auditoria debe terminar en .mdb: {}'.format(destino))
    if ruta_principal:
        principal = Path(str(ruta_principal)).expanduser().resolve()
        # Windows trata nombres de archivos sin distinguir mayusculas.
        from os.path import normcase
        if normcase(str(destino)) == normcase(str(principal)):
            raise ValueError('La MDB de auditoria no puede ser la MDB principal')
    if destino.exists() and not destino.is_file():
        raise RuntimeError('La ruta de auditoria no es un archivo: {}'.format(destino))

    creada = False
    if not destino.exists():
        # Solo se crean carpetas en la ruta de AUDITORIA, nunca en la principal.
        destino.parent.mkdir(parents=True, exist_ok=True)
        log('MDB de auditoria no encontrada. Creando: {}'.format(destino))
        crear_mdb_vacia(destino, driver)
        creada = True

    # La verificacion del esquema es obligatoria incluso en una MDB existente.
    # MDB vacia: crea las tablas; MDB parcialmente inicializada: ERROR seguro.
    conexion = abrir_access(str(destino), driver)
    try:
        esquema_creado = inicializar_esquema(conexion)
    except Exception:
        conexion.close()
        raise
    if creada:
        estado = 'CREADA'
        log('MDB de auditoria creada e inicializada: {}'.format(destino))
    elif esquema_creado:
        estado = 'INICIALIZADA'
        log('MDB de auditoria existente y vacia: tablas inicializadas en {}'.format(destino))
    else:
        estado = 'REUTILIZADA'
        log('MDB de auditoria existente: esquema valido; historial conservado ({})'.format(destino))
    return conexion, estado


def comprobar_pendientes(con):
    """Bloquea nuevas importaciones cuando existen lotes PREPARADO o REVISION."""
    cur = con.cursor()
    cur.execute(
        """
            SELECT
                [id_lote],
                [cod_producto],
                [cod_modelo],
                [cod_tela],
                [cod_color],
                [estado]
            FROM [auditoria_lotes]
            WHERE [estado] IN ('PREPARADO','REVISION')
        """,
    )
    pendientes = cur.fetchall()
    if pendientes:
        detalle = '; '.join('{}: {}-{}-{}-{} ({})'.format(*(
            r[0], r[1], r[2], r[3], r[4], r[5])) for r in pendientes[:8])
        raise RuntimeError('Existen {} lotes de auditoria sin conciliar: {}. '
                           'Revisar MDB principal y auditoria antes de repetir la carga; '
                           'no cambiar estados manualmente sin confirmar datos.'.format(
                               len(pendientes), detalle))


# -- REGISTRO TRANSACCIONAL: cabecera, movimientos y estado previo --
def registrar_lote(con, clave, usuario, operaciones, snapshot, ejecucion_id=None):
    """Persiste preimagen+acciones previstas, ANTES de tocar MDB principal."""
    ejecucion_id = ejecucion_id or str(uuid.uuid4())
    ahora = datetime.now()
    cur = con.cursor()
    try:
        cur.execute(
            """
                INSERT INTO [auditoria_lotes] (
                    [ejecucion_id],
                    [cod_producto],
                    [cod_modelo],
                    [cod_tela],
                    [cod_color],
                    [estado],
                    [fecha_inicio],
                    [cantidad_operaciones],
                    [cantidad_snapshot],
                    [detalle]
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
                    ?
                )
            """,
            (ejecucion_id, clave[0], clave[1], clave[2], clave[3],
                                 'PREPARADO', ahora, len(operaciones), len(snapshot),
                                 'Copia previa por producto-modelo-tela-color, todos los talles/letras'),
        )
        cur.execute(
            """
                SELECT @@IDENTITY
            """,
        )
        lote_id = int(cur.fetchone()[0])
        sql_accion = ("""
            INSERT INTO [auditoria_estructura] (
                [id_lote],
                [accion],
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
                [tipo],
                [m2],
                [cantmoldes],
                [metrolineal],
                [anchovtc],
                [AnchoUtil],
                [archivo],
                [hoja],
                [fila_excel]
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
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                ?
            )
            """)
        for op in operaciones:
            r = op.registro
            anterior = op.clave_anterior
            obs_auditoria = ('IDENTIFICACION_ANTERIOR={} / talle {} / ancho {}'.format(
                ' / '.join(str(c) for c in anterior[:3]), r.cod_talle, anterior[3])
                if anterior and op.accion in ('CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR') else '')
            # La columna accion de auditoria es TEXT(10): etiquetas cortas.
            accion_auditoria = {
                'CAMBIO_CODIGOS': 'CAMBIO', 'BAJA_SOBRANTE': 'BAJA',
                'BAJA_ANTERIOR': 'BAJA_ANT',
            }.get(op.accion, op.accion)
            tipo = 1 if op.accion == 'ALTA' else (2 if op.accion in ('BAJA_SOBRANTE', 'BAJA_ANTERIOR') else 3)
            cur.execute(sql_accion, (
                lote_id, accion_auditoria, r.cod_producto, r.cod_modelo, r.cod_tela,
                r.cod_talle, r.cod_color, r.letra, r.cod_material, r.cod_sub_material,
                r.color, float(op.cantidad_final), float(op.precio), usuario,
                ahora, 0., float(op.total_cargado), op.completo_mat,
                obs_auditoria, float(op.desperdicio), tipo, float(r.m2),
                float(r.moldes), float(r.m), float(r.ancho_vtc), 0.,
                r.archivo[:255], r.hoja[:100], r.fila))
        sql_snap = ("""
            INSERT INTO [auditoria_estructura1] (
                [id_lote],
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
                [tipo],
                [m2],
                [hora],
                [AnchoUtil],
                [cantmoldes],
                [metrolineal],
                [anchovtc]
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
                ?,
                ?,
                ?,
                ?
            )
            """)
        hora = ahora.replace(year=1899, month=12, day=30, second=0, microsecond=0)
        for fila in snapshot:
            f = {str(k).lower(): v for k, v in fila.items()}
            cur.execute(sql_snap, (
                lote_id, f['cod_producto'], f['cod_modelo'], f['cod_tela'],
                f['cod_talle'], f['cod_color'], f['letra'], f['cod_material'],
                f['cod_sub_material'], f['color'], float(_d(f['cantidad'])),
                float(_d(f['ultimo_precio'])), usuario, ahora,
                float(_d(f['total_muestra'])), float(_d(f['total_cargado'])),
                int(_d(f['completo'])), f.get('observaciones') or '',
                float(_d(f['desperdicio'])), lote_id, float(_d(f['m2'])), hora,
                float(_d(f['anchoutil'])), float(_d(f['cantmoldes'])),
                float(_d(f['metrolineal'])), float(_d(f['anchovtc']))))
        con.commit()
        return lote_id
    except Exception:
        con.rollback()
        raise


# -- CONCILIACIÓN Y ESTADOS DEL LOTE --
def cambiar_estado(con, lote_id, estado, detalle=''):
    """Finaliza un lote PREPARADO como APLICADO, CANCELADO o REVISION.

    Verifica el estado grabado antes de confirmar la transacción de auditoría."""
    if estado not in ('APLICADO', 'CANCELADO', 'REVISION'):
        raise ValueError('Estado de auditoria no permitido')
    cur = con.cursor()
    cur.execute(
        """
            UPDATE [auditoria_lotes]
            SET
                [estado] = ?,
                [fecha_fin] = ?,
                [detalle] = ?
            WHERE [id_lote] = ?
                AND [estado] = ?
        """,
        (estado, datetime.now(), detalle[:60000], lote_id, 'PREPARADO'),
    )
    # Algunos drivers Access devuelven rowcount=-1 aun para un UPDATE valido.
    cur.execute(
        """
            SELECT [estado]
            FROM [auditoria_lotes]
            WHERE [id_lote] = ?
        """,
        (lote_id,),
    )
    fila = cur.fetchone()
    if fila is None or str(fila[0]) != estado:
        con.rollback()
        raise RuntimeError('No se pudo actualizar estado del lote {}'.format(lote_id))
    con.commit()


def listar_lotes_pendientes(con):
    """Devuelve los lotes PREPARADO y REVISION para diagnóstico o conciliación."""
    cur = con.cursor()
    cur.execute(
        """
            SELECT
                [id_lote],
                [cod_producto],
                [cod_modelo],
                [cod_tela],
                [cod_color],
                [estado],
                [cantidad_operaciones],
                [cantidad_snapshot],
                [fecha_inicio]
            FROM [auditoria_lotes]
            WHERE [estado] IN ('PREPARADO','REVISION')
            ORDER BY [id_lote]
        """,
    )
    return cur.fetchall()


def resolver_lote_manual(con, lote_id, estado, operador):
    """SOLO despues de verificar en ambas MDB el resultado del lote pendiente."""
    if estado not in ('APLICADO', 'CANCELADO'):
        raise ValueError('Estado final invalido')
    cur = con.cursor()
    cur.execute(
        """
            UPDATE [auditoria_lotes]
            SET
                [estado] = ?,
                [fecha_fin] = ?,
                [detalle] = ?
            WHERE [id_lote] = ?
                AND [estado] IN ('PREPARADO','REVISION')
        """,
        (estado, datetime.now(),
                         'CONCILIACION MANUAL por {}: resultado verificado en ambas MDB'.format(
                             operador[:150]), lote_id),
    )
    cur.execute(
        """
            SELECT [estado]
            FROM [auditoria_lotes]
            WHERE [id_lote] = ?
        """,
        (lote_id,),
    )
    fila = cur.fetchone()
    if fila is None or str(fila[0]) != estado:
        con.rollback()
        raise RuntimeError('Lote inexistente o ya cerrado: {}'.format(lote_id))
    con.commit()
