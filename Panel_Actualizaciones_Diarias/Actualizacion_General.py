import logging
from pathlib import Path
from datetime import date
from time import perf_counter
import pyodbc
import traceback
import sys
from configuracion_sonder import leer_configuracion

# 1. CONFIGURACION
# ============================================================

# Las rutas se obtienen del archivo configuracion.ini, junto a los ejecutables.
CARPETA_PROGRAMA = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
                    else Path(__file__).resolve().parent)

# [COMPATIBILIDAD ONEDIR] PyInstaller coloca cada .exe en su propia subcarpeta.
# Configuracion y logs siguen estando en la carpeta comun de distribucion.
if getattr(sys, "frozen", False) and CARPETA_PROGRAMA.name == Path(sys.executable).stem:
    CARPETA_PROGRAMA = CARPETA_PROGRAMA.parent
RUTAS = leer_configuracion(CARPETA_PROGRAMA, requiere_entradas=True,
                           requiere_reloj=True)
CARPETA_ACTU_STOCK = RUTAS.entradas
BASE_GESINA_N = RUTAS.base_access
BASE_GESINA_RELOJ = RUTAS.base_reloj
ARCHIVO_LOG = CARPETA_PROGRAMA / "actualizacion_general.log"

# 2. LOG
# ============================================================

# [COMPATIBILIDAD PYTHON 3.8.10] basicConfig(encoding=...) existe desde 3.9.
# Usar FileHandler(encoding="utf-8") para conservar el formato y la escritura UTF-8.
logging.basicConfig(
    handlers=[logging.FileHandler(ARCHIVO_LOG, encoding="utf-8")],
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger(__name__)
logger.info("========== GENERAL | ETAPA 1 | INICIO ==========")

# 3. CONEXION A ACCESS
# ============================================================

def conectar_access(ruta_base):

    drivers = [
        driver
        for driver in pyodbc.drivers()
        if "Access" in driver
    ]

    if not drivers:
        raise RuntimeError(
            "No se encontró un driver ODBC de Microsoft Access."
        )

    driver = next(
        (
            driver
            for driver in drivers
            if "*.mdb, *.accdb" in driver
        ),
        drivers[0]
    )

    cadena = (
        f"DRIVER={{{driver}}};"
        f"DBQ={ruta_base};"
    )

    return pyodbc.connect(
        cadena,
        autocommit=False
    )

# 4. FUNCIONES GENERALES
# ============================================================

def ejecutar_sql(con, sql, parametros=None):

    cursor = con.cursor()

    try:
        if parametros is None:
            cursor.execute(sql)
        else:
            cursor.execute(sql, parametros)

    finally:
        cursor.close()

def importar_csv_directo_access(con, archivo, tabla, columnas_destino, columnas_origen, convertir_a_long = None):
    """
    Importa un CSV directamente desde el motor de Access.

    Access lee el CSV usando Schema.ini y ejecuta un único
    INSERT INTO ... SELECT ..., evitando insertar fila por fila
    mediante pyodbc.

    Las columnas indicadas en convertir_a_long se leen como Double
    desde Schema.ini y se convierten con CLng() antes del INSERT.
    Esto permite importar correctamente valores de FoxPro como
    15.0000000, 450.0000000 o -515.0000000 hacia campos INTEGER.
    """

    if len(columnas_destino) != len(columnas_origen):
        raise ValueError(
            f"{archivo}: la cantidad de columnas de origen "
            f"({len(columnas_origen)}) no coincide con destino "
            f"({len(columnas_destino)})."
        )

    ruta_csv = CARPETA_ACTU_STOCK / archivo
    ruta_schema = CARPETA_ACTU_STOCK / "Schema.ini"

    if not ruta_csv.exists():
        raise FileNotFoundError(
            f"No se encontró el archivo: {ruta_csv}"
        )

    if not ruta_schema.exists():
        raise FileNotFoundError(
            f"No se encontró Schema.ini: {ruta_schema}"
        )

    convertir_a_long = set(convertir_a_long or [])

    campos_destino = ", ".join(
        f"[{columna}]"
        for columna in columnas_destino
    )

    expresiones_origen = []

    for columna in columnas_origen:

        # None significa cargar NULL en la columna destino
        if columna is None:
            expresiones_origen.append("NULL")

        # Columnas Double del CSV que deben convertirse a entero
        elif columna in convertir_a_long:
            expresiones_origen.append(
                f"CLng([{columna}])"
            )

        # Columna normal
        else:
            expresiones_origen.append(
                f"[{columna}]"
            )

    campos_origen = ", ".join(expresiones_origen)

    # Access referencia los CSV externos como archivo#csv
    nombre_access = archivo.replace(".", "#")

    carpeta = str(CARPETA_ACTU_STOCK)

    sql = f"""
        INSERT INTO [{tabla}]
        ({campos_destino})
        SELECT
            {campos_origen}
        FROM
            [Text;DATABASE={carpeta}].[{nombre_access}]
    """

    cursor = con.cursor()
    inicio = perf_counter()

    try:
        cursor.execute(sql)

        segundos = perf_counter() - inicio

        '''logger.info(
            "%s importado directamente a %s en %.2f segundos",
            archivo,
            tabla,
            segundos
        )'''

    finally:
        cursor.close()

# 5. BORRADOS
# ============================================================

def borrar_pedidos_stock(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM TMP_PEDIDOS_STOCK
        """
    )

def borrar_pedidos_equipos_presea(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM PEDIDOS_EQUIPOS_PRESEA
        """
    )

def borrar_pedidos_encabezado(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM TMP_PEDIDOS_ENCABEZADO
        """
    )

def borrar_stock_show_1(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM stockshow1
        """
    )

def borrar_stock_show(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM StockShow
        """
    )

def borrar_pedprod(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM Recep_Pedi
        """
    )

def borrar_hs_reloj(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM  HS_RELOJ
        """
    )

def borrar_propresea(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM propresea
        """
    )

def borrar_mat_prima_pendiente(con):

    ejecutar_sql(
        con,
        """
        DELETE * FROM pendientes
        """
    )

# 6. REGISTROS FIJOS
# ============================================================

COLUMNAS = [
    "Nro_pedido",
    "cod_producto",
    "cod_modelo",
    "cod_tela",
    "cod_talle",
    "cod_color",
    "letra",
    "cantidad_pedido",
    "cantidad_existente_caja",
    "cantidad_faltante",
    "cantidad_entregado",
    "observaciones",
    "cant_fact",
    "tipo_pedido",
    "cod_usuario",
    "fecha_carga",
    "tipo_talles",
    "tipo_productos",
    "fecha_entrega",
]

def insertar_registros_fijos_pedidos(conn):

    campos = ", ".join(
        f"[{columna}]"
        for columna in COLUMNAS
    )

    placeholders = ", ".join(
        "?"
        for _ in COLUMNAS
    )

    sql = f"""
        INSERT INTO [TMP_PEDIDOS_STOCK]
        ({campos})
        VALUES
        ({placeholders})
    """

    # Solo los valores que cambian entre registros
    registros = [
        (1100001414,"099"),
        (1100001414,"097"),
        (1100001459,"095"),
        (1100001414,"096"),
        (1100001436,"098"),
    ]

    # Construimos las 5 filas completas
    valores = [
        (
            nro_pedido,
            cod_producto,
            "99",
            "99",
            "99",
            "99",
            "*",
            0,
            0,
            1,
            0,
            " ",
            0,
            3,
            0,
            date(2021, 1, 2),
            0,
            0,
            date(2021, 2, 1),
        )
        for nro_pedido, cod_producto in registros
    ]

    cursor = conn.cursor()

    try:
        cursor.executemany(
            sql,
            valores
        )

    finally:
        cursor.close()

# 7. COLUMNAS DESTINO
# ============================================================

COLUMNAS_STOCK = [
    "Nro_pedido",
    "cod_producto",
    "cod_modelo",
    "cod_tela",
    "cod_talle",
    "cod_color",
    "letra",
    "cantidad_pedido",
    "cantidad_existente_caja",
    "cantidad_faltante",
    "cantidad_entregado",
    "observaciones",
    "cant_fact",
    "tipo_pedido",
    "cod_usuario",
    "fecha_carga",
    "tipo_talles",
    "tipo_productos",
    "fecha_entrega",
]

COLUMNAS_ENCABEZADO = [
    "nro_pedido",
    "nro_cliente",
    "fecha_pedido",
    "hora_pedido",
    "fecha_prevista",
    "forma_envio",
    "condicion_venta",
    "vendedora",
    "observaciones",
    "cod_usuario",
    "fech_carga",
    "pedido_cerrado",
    "tipo_pedido",
]

COLUMNAS_EQUIPOS = [
    "Nro_pedido",
    "cod_producto",
    "cod_modelo",
    "cod_tela",
    "cod_talle",
    "cod_color",
    "letra",
    "cantidad_pedido",
    "cantidad_existente_caja",
    "cantidad_faltante",
    "cantidad_entregado",
    "observaciones",
    "cant_fact",
    "tipo_pedido",
    "cod_usuario",
    "fecha_carga",
    "tipo_talles",
    "tipo_productos",
    "fecha_entrega",
    "Cod_Cli",
]

COLUMNAS_STOCK_1Y2 = [
    "campo1",
    "campo2",
    "campo3",
    "campo4",
    "campo5"
]

COLUMNAS_RECEP_PEDI = [
    "cod_producto",
    "cod_modelo",
    "cod_tela",
    "cod_talle",
    "cod_color",
    "fecha",
    "cant",
    "pedido"
]

COLUMNAS_PENDIENTES = [
    "cod_mat",
    "cod_sub",
    "cod_color",
    "cantidad",
    "cant_recibida",
    "cant_reprodu",
    "cant_perdida",
    "cant_cancelada",
    "fecha",
    "fecha_entrega",
    "proveedor",
    "formulario",
    "precio",
    "Campo15",
    "obs",
    "Tipo",
    "nnrumero"
]

COLUMNAS_TXT = [
    "CODIGO",
    "cod_prod1",
    "cod_model1",
    "cod_tela1",
    "cod_talle1",
    "cod_colo1",
    "LE"
]

# 8. IMPORTACIONES CSV -> ACCESS
# ============================================================

def importar_deta_ped_show(con):

    importar_csv_directo_access(
        con,
        archivo="deta_ped_show.csv",
        tabla="TMP_PEDIDOS_STOCK",
        columnas_destino=COLUMNAS_STOCK,
        columnas_origen=[
            "nro_ped",
            "prod",
            "model",
            "tela",
            "talle",
            "color",
            "letra",
            "r",
            "r1",
            "canti",
            "r2",
            "r7",
            "r3",
            "tipo_ped",
            "r4",
            "fecha",
            "r5",
            "r6",
            "fecha_ent",
        ],
        convertir_a_long={
            "r",
            "canti",
        }
    )

def importar_deta_ped_cli(con):

    importar_csv_directo_access(
        con,
        archivo="deta_ped_cli.csv",
        tabla="TMP_PEDIDOS_STOCK",
        columnas_destino=COLUMNAS_STOCK,
        columnas_origen=[
            "nnumero",
            "prod",
            "model",
            "tela",
            "talle",
            "color",
            "letra",
            "a",
            "a1",
            "cantidad",
            "a2",
            "b1",
            "a3",
            "tipo_ped",
            "a4",
            "fecha",
            "a5",
            "a6",
            "fecha_ent",
        ],
        convertir_a_long={
            "cantidad",
        }
    )

def importar_presu_equ(con):

    importar_csv_directo_access(
        con,
        archivo="presu_equ.csv",
        tabla="TMP_PEDIDOS_STOCK",
        columnas_destino=COLUMNAS_STOCK,
        columnas_origen=[
            "nnumero",
            "prod",
            "model",
            "tela",
            "talle",
            "color",
            "letra",
            "cant_ped",
            "a",
            "cant_falt",
            "a1",
            "b1",
            "a2",
            "tipo_ped",
            "a3",
            "fecha",
            "a4",
            "a5",
            "fecha_ent",
        ],
        convertir_a_long={
            "cant_ped",
            "cant_falt",
        }
    )

def importar_deta_ped_cli_1(con):

    importar_csv_directo_access(
        con,
        archivo="deta_ped_cli_1.csv",
        tabla="TMP_PEDIDOS_STOCK",
        columnas_destino=COLUMNAS_STOCK,
        columnas_origen=[
            "nnumero",
            "prod",
            "model",
            "tela",
            "talle",
            "color",
            "letra",
            "a",
            "a1",
            "cantidad",
            "a2",
            "b1",
            "a3",
            "tipo_ped",
            "a4",
            "fecha",
            "a5",
            "a6",
            "fecha_ent",
        ],
        convertir_a_long={
            "cantidad",
        }
    )

def importar_enc_ped_cli(con):

    importar_csv_directo_access(
        con,
        archivo="enc_ped_cli.csv",
        tabla="TMP_PEDIDOS_ENCABEZADO",
        columnas_destino=COLUMNAS_ENCABEZADO,
        columnas_origen=[
            "numero",
            "cliente",
            "fecha",
            "hora_cred",
            "fecha_ent",
            "a1",
            "a2",
            "b1",
            "b2",
            "a3",
            "fecha1",
            "a4",
            "tipo_ped",
        ]
    )

def importar_presup_enca(con):

    importar_csv_directo_access(
        con,
        archivo="presup_enca.csv",
        tabla="TMP_PEDIDOS_ENCABEZADO",
        columnas_destino=COLUMNAS_ENCABEZADO,
        columnas_origen=[
            "numero",
            "cliente",
            "fecha",
            "hora_cred",
            "fecha_ent",
            "a1",
            "a2",
            "b1",
            "b2",
            "a3",
            "fecha1",
            "a4",
            "tipo_ped",
        ]
    )

def importar_enc_plani(con):

    importar_csv_directo_access(
        con,
        archivo="enc_plani.csv",
        tabla="TMP_PEDIDOS_ENCABEZADO",
        columnas_destino=COLUMNAS_ENCABEZADO,
        columnas_origen=[
            "nro_ped",
            "cliente",
            "fecha",
            "hora_autor",
            "fecha_ent",
            "a1",
            "a2",
            "b1",
            "b2",
            "a3",
            "fecha1",
            "a4",
            "tipo_ped",
        ]
    )

def importar_ped_muestra(con):

    importar_csv_directo_access(
        con,
        archivo="ped_muestra.csv",
        tabla="Pedidos_Equipos_Presea",
        columnas_destino=COLUMNAS_EQUIPOS,
        columnas_origen=[
            "nro_ped",
            "prod",
            "model",
            "tela",
            "talle",
            "color",
            "letra",
            "cantidad",
            "r1",
            "r",
            "r5",
            "r7",
            "r2",
            "tipo_ped",
            "r3",
            "fecha",
            "r4",
            "r6",
            "fecha_ent",
            "clie",
        ],
        convertir_a_long={
            "cantidad",
            "r",
        }
    )

def importar_ped_equ(con):

    importar_csv_directo_access(
        con,
        archivo="ped_equ.csv",
        tabla="Pedidos_Equipos_Presea",
        columnas_destino=COLUMNAS_EQUIPOS,
        columnas_origen=[
            "nnumero",
            "prod",
            "model",
            "tela",
            "talle",
            "color",
            "letra",
            "cant_ped",
            "a",
            "cant_falt",
            "a1",
            "b1",
            "a2",
            "tipo_ped",
            "a3",
            "fecha",
            "a4",
            "a5",
            "fecha_ent",
            "cliente",
        ],
        convertir_a_long={
            "cant_ped",
            "cant_falt",
        }
    )

def importar_stock2(con):

    importar_csv_directo_access(
        con,
        archivo="stock2.csv",
        tabla="stockshow",
        columnas_destino=COLUMNAS_STOCK_1Y2,
        columnas_origen=[
            "c_alfa",
            "codigo",
            "dep",
            "cant1",
            None,
        ],
    )

def importar_stock1(con):

    importar_csv_directo_access(
        con,
        archivo="stock1.csv",
        tabla="stockshow",
        columnas_destino=COLUMNAS_STOCK_1Y2,
        columnas_origen=[
            "c_alfa",
            "cod",
            "dep",
            "cant1",
            "pre"
        ],
    )

def importar_pedido_produc(con):

    importar_csv_directo_access(
        con,
        archivo="pedido_produc.csv",
        tabla="Recep_Pedi",
        columnas_destino=COLUMNAS_RECEP_PEDI,
        columnas_origen=[
            "cod_prod1",
            "cod_model1",
            "cod_tela1",
            "cod_talle1",
            "cod_colo1",
            "fecha",
            "cantidad",
            "pedido",
        ],
        convertir_a_long={
            "cantidad",
        }
    )

def importar_TXT(con):

    importar_csv_directo_access(
        con,
        archivo="cod_aut_para_sonder.txt",
        tabla="ProPresea",
        columnas_destino=COLUMNAS_TXT,
        columnas_origen=[
            "Col001",
            "Col002",
            "Col003",
            "Col004",
            "Col005",
            "Col006",
            "Col007",
        ],
    )

def importar_insumos(con):

    importar_csv_directo_access(
        con,
        archivo="insumos.csv",
        tabla="Pendientes",
        columnas_destino=COLUMNAS_PENDIENTES,
        columnas_origen=[
            "cod_mat",
            "cod_s_mat",
            "cod_col",
            "cant",
            "cant_r",
            "cant_rp",
            "cant_p",
            "cant_c",
            "fech",
            "fech_e",
            "prove",
            "form",
            "pre",
            "nrpnot",
            "obs",
            "sector",
            "nnumero",
        ],
        convertir_a_long={
            "cant",
        }
    )

def importar_hs_reloj(conn):

    sql = f"""
        INSERT INTO [HS_RELOJ]
        (
            [Legajo],
            [Fecha],
            [Min_Trabaj],
            [Llegadas_tarde],
            [Origen],
            [Ingreso],
            [Salida],
            [ubicacion]
        )

        SELECT
            [Legajo],
            [Fecha],
            [Min_Trabaj],
            [Llegadas_tarde],
            [Origen],
            [Ingreso],
            [Salida],
            [ubicacion]

        FROM [Hs_reloj]
        IN '{BASE_GESINA_RELOJ}'

        WHERE [Fecha] > #12/31/2025#
    """

    ejecutar_sql(
        conn,
        sql
    )

# 9. EJECUTOR DE TAREAS
# ============================================================

def ejecutar_tarea(nombre, funcion, con, errores):

    logger.info(
        "INICIO | %s",
        nombre
    )

    print(f"Ejecutando: {nombre}...",end=" ")

    inicio = perf_counter()

    try:
        funcion(con)

        segundos = perf_counter() - inicio

        print(f"OK ({segundos:.2f} s)")

        logger.info(
            "OK | %s | %.2f segundos",
            nombre,
            segundos
        )

        return True

    except Exception as exc:

        segundos = perf_counter() - inicio

        detalle_traceback = traceback.format_exc()

        print(f"ERROR ({segundos:.2f} s)")

        # Guardo toda la información para mostrarla al final
        errores.append(
            {
                "tarea": nombre,
                "error": str(exc),
                "traceback": detalle_traceback
            }
        )

        logger.error(
            "ERROR | %s | %.2f segundos\n%s",
            nombre,
            segundos,
            detalle_traceback
        )

        return False

def ejecutar_y_registrar(nombre, funcion, con, tareas_fallidas, errores):
    '''Esta función es un paso extra a ejecutar_tarea() que agrega la tarea a la lista 
    de tareas fallidas si llega a fallar'''

    resultado = ejecutar_tarea(nombre, funcion, con, errores)

    if not resultado:

        tareas_fallidas.append(nombre)

    return resultado

# 10. FLUJO PRINCIPAL
# ============================================================

def actualizar_pedidos():
    '''Esta función es todo el funcionamiento del proceso de la actualización de pedidos. 
    Cada paso es la ejecución de ejecutar_y_registrar() para una tarea determinada.

    Hay tareas que se ejecutan aunque la anterior falle y otras que se ejecutan solo si la anterior sale okey'''

    print("=" * 60)
    print("ACTUALIZACION GENERAL")
    print("=" * 60)

    logger.info("==========================================")
    logger.info("INICIO ACTUALIZACION GENERAL")
    logger.info(" ")

    con_n = None
    inicio_total = perf_counter()

    tareas_fallidas = []
    tareas_omitidas = []
    errores = []

    estado_transaccion = "NO FINALIZADA"

    # ========================================================
    # FUNCION AUXILIAR PARA REGISTRAR TAREAS OMITIDAS
    # ========================================================

    def omitir_tarea(nombre, motivo):
        '''Registro de una tarea que se omitió porque falló una con mayor jerarquía'''
        tareas_omitidas.append(
            {
                "tarea": nombre,
                "motivo": motivo
            }
        )

        logger.warning(
            "OMITIDA | %s | %s",
            nombre,
            motivo
        )

        print(f"OMITIDA: {nombre} ({motivo})")

    def omitir_tareas(nombres, motivo):
        '''Registro de las tareas que se omitieron porque falló una con mayor jerarquía'''

        for nombre in nombres:
            omitir_tarea(nombre, motivo)

    try:
        # ====================================================
        # CONEXION PRINCIPAL -> gesinaN.mdb
        # ====================================================

        con_n = conectar_access(BASE_GESINA_N)

        print("Conexión a gesinaN: OK")

        # ====================================================
        # 1. RAMA 1: HS RELOJ
        # ====================================================

        resultado_hs_reloj = ejecutar_y_registrar(
            "Limpiar HS Reloj",
            borrar_hs_reloj,
            con_n,
            tareas_fallidas,
            errores,
        )
        if resultado_hs_reloj:
            # ====================================================
            # 1-2. gesinaReloj -> gesinaN
            # ====================================================

            ejecutar_y_registrar(
                "Importar HS Reloj desde gesinaReloj",
                importar_hs_reloj,
                con_n,
                tareas_fallidas,
                errores
            )
        else:
            omitir_tarea(
                "Importar HS Reloj desde gesinaReloj",
                "Limpiar HS Reloj falló"
            )

        # ====================================================
        # 2. RAMA 2: LIMPIAR STOCK SHOW 1
        # ====================================================

        resultado_stock_show1 = ejecutar_y_registrar(
            "Limpiar Stock Show 1",
            borrar_stock_show_1,
            con_n,
            tareas_fallidas,
            errores
        )

        if resultado_stock_show1:
            # ====================================================
            # 2-1. LIMPIAR STOCK SHOW
            # ====================================================

            resultado_stock_show = ejecutar_y_registrar(
                "Limpiar Stock Show",
                borrar_stock_show,
                con_n,
                tareas_fallidas,
                errores
            )

            if resultado_stock_show:
                # ====================================================
                # 2-1-1. Importar stock2
                # ====================================================
                ejecutar_y_registrar(
                    "Importar stock2",
                    importar_stock2,
                    con_n,
                    tareas_fallidas,
                    errores
                )
                # ====================================================
                # 2-1-2. Importar stock1
                # ====================================================
                ejecutar_y_registrar(
                    "Importar stock1",
                    importar_stock1,
                    con_n,
                    tareas_fallidas,
                    errores
                )
                # ====================================================
                # 2-2. BORRAR PEDIDOS ENCABEZADO
                # ====================================================
                resultado_pedidos_encabezado = ejecutar_y_registrar(
                    "Limpiar Pedidos Encabezado",
                    borrar_pedidos_encabezado,
                    con_n,
                    tareas_fallidas,
                    errores
                )

                if resultado_pedidos_encabezado:
                    # ====================================================
                    # 2-3. BORRAR PEDIDOS STOCK
                    # ====================================================

                    resultado_stock = ejecutar_y_registrar(
                        "Limpiar Pedidos Stock",
                        borrar_pedidos_stock,
                        con_n,
                        tareas_fallidas,
                        errores
                    )

                    if resultado_stock:
                        # ====================================================
                        # 2-3-1. IMPORTACIONES DE CSV'S QUE SALEN DE BORRAR PEDIDOS STOCK
                        # ====================================================

                        # ----------------------------------------------------
                        # Importar enc_ped_cli
                        # ----------------------------------------------------
                        ejecutar_y_registrar(
                            "Importar enc_ped_cli",
                            importar_enc_ped_cli,
                            con_n,
                            tareas_fallidas,
                            errores
                        )
                        # ----------------------------------------------------
                        # Importar enc_plani
                        # ----------------------------------------------------
                        ejecutar_y_registrar(
                            "Importar enc_plani",
                            importar_enc_plani,
                            con_n,
                            tareas_fallidas,
                            errores
                        )
                        # ----------------------------------------------------
                        # Importar deta_ped_show
                        # ----------------------------------------------------
                        ejecutar_y_registrar(
                            "Importar deta_ped_show",
                            importar_deta_ped_show,
                            con_n,
                            tareas_fallidas,
                            errores
                        )
                        # ----------------------------------------------------
                        # Importar deta_ped_cli
                        # ----------------------------------------------------
                        ejecutar_y_registrar(
                            "Importar deta_ped_cli",
                            importar_deta_ped_cli,
                            con_n,
                            tareas_fallidas,
                            errores
                        )
                        # ----------------------------------------------------
                        # Importar presup_enca
                        # ----------------------------------------------------
                        ejecutar_y_registrar(
                            "Importar presup_enca",
                            importar_presup_enca,
                            con_n,
                            tareas_fallidas,
                            errores
                        )
                        # ----------------------------------------------------
                        # Importar deta_ped_cli_1
                        # ----------------------------------------------------
                        ejecutar_y_registrar(
                            "Importar deta_ped_cli_1",
                            importar_deta_ped_cli_1,
                            con_n,
                            tareas_fallidas,
                            errores
                        )
                        # ----------------------------------------------------
                        # [CORRECCION PRESUPUESTOS] Importar presu_equ
                        # IMPORTANTE: TMP_PEDIDOS_STOCK debe limpiarse ANTES de esta carga.
                        # En la version anterior se importaba antes del DELETE y se perdian
                        # los detalles de los presupuestos. Se conserva el resto del orden.
                        # ----------------------------------------------------
                        ejecutar_y_registrar(
                            "Importar presu_equ",
                            importar_presu_equ,
                            con_n,
                            tareas_fallidas,
                            errores
                        )
                        # ====================================================
                        # 2-3-2. LIMPIAR PEDPROD
                        # ====================================================
                        resultado_pedprod = ejecutar_y_registrar(
                            "Limpiar pedprod",
                            borrar_pedprod,
                            con_n,
                            tareas_fallidas,
                            errores
                        )

                        if resultado_pedprod:
                            # ====================================================
                            # 2-3-2-1. Importar pedido_produc
                            # ====================================================
                            ejecutar_y_registrar(
                                "Importar pedido_produc",
                                importar_pedido_produc,
                                con_n,
                                tareas_fallidas,
                                errores
                            )

                        else:
                            omitir_tarea(
                                "Importar pedido_produc",
                                "Limpiar pedprod falló"
                            )

                        # ====================================================
                        # 2-3-3. ELIMINAR PEDIDOS EQUIPOS PRESEA
                        # ====================================================
                        resultado_equipos = ejecutar_y_registrar(
                            "Eliminar Pedidos Equipos Presea",
                            borrar_pedidos_equipos_presea,
                            con_n,
                            tareas_fallidas,
                            errores
                        )

                        if resultado_equipos:
                            # ====================================================
                            # 2-3-3-1. Importar ped_equ
                            # ====================================================
                            ejecutar_y_registrar(
                                "Importar ped_equ",
                                importar_ped_equ,
                                con_n,
                                tareas_fallidas,
                                errores
                            )
                            # ====================================================
                            # 2-3-3-2. Importar ped_muestra
                            # ====================================================
                            ejecutar_y_registrar(
                                "Importar ped_muestra",
                                importar_ped_muestra,
                                con_n,
                                tareas_fallidas,
                                errores
                            )

                        else:
                            omitir_tareas(
                                [
                                    "Importar ped_equ",
                                    "Importar ped_muestra",
                                ],
                                "Eliminar Pedidos Equipos Presea falló"
                            )

                        # =============================================================
                        # 2-3-4. INGRESAR REGISTRO EN PEDIDOS 9699, 9799, 9899 y 9999
                        # =============================================================
                        ejecutar_y_registrar(
                            "Ingresar Registros en pedidos 9699, 9799, 9899 y 9999",
                            insertar_registros_fijos_pedidos,
                            con_n,
                            tareas_fallidas,
                            errores
                        )
                        # =================================================
                        # 2-3-5. BORRAR MATERIA PRIMA PENDIENTES
                        # =================================================
                        resultado_pendientes = ejecutar_y_registrar(
                            "Limpiar Materia Prima Pendientes",
                            borrar_mat_prima_pendiente,
                            con_n,
                            tareas_fallidas,
                            errores
                        )

                        if resultado_pendientes:
                            # =================================================
                            # 2-3-5-1. Importar insumos
                            # =================================================                            
                            ejecutar_y_registrar(
                                "Importar insumos",
                                importar_insumos,
                                con_n,
                                tareas_fallidas,
                                errores
                            )

                        else:
                            omitir_tarea(
                                "Importar insumos",
                                "Limpiar Materia Prima Pendientes falló"
                            )

                        # =================================================
                        # 2-3-6. BORRAR MATERIA PRIMA PENDIENTES
                        # =================================================
                        resultado_propresea = ejecutar_y_registrar(
                            "Limpiar ProPresea",
                            borrar_propresea,
                            con_n,
                            tareas_fallidas,
                            errores
                        )

                        if resultado_propresea:
                            # =================================================
                            # 2-3-6-1. TXT
                            # =================================================
                            ejecutar_y_registrar(
                                "Importar cod_aut_para_sonder.txt",
                                importar_TXT,
                                con_n,
                                tareas_fallidas,
                                errores
                            )

                        else:
                            omitir_tarea(
                                "Importar cod_aut_para_sonder.txt",
                                "Limpiar ProPresea falló"
                            )
                        
                    else:
                        omitir_tareas(
                            [
                                "Importar enc_ped_cli",
                                "Importar enc_plani",
                                "Importar deta_ped_show",
                                "Importar deta_ped_cli",
                                "Importar presup_enca",
                                "Importar deta_ped_cli_1",
                                "Importar presu_equ",
                                "Limpiar pedprod",
                                "Importar pedido_produc",
                                "Eliminar Pedidos Equipos Presea",
                                "Importar ped_equ",
                                "Importar ped_muestra",
                                "Ingresar Registros en pedidos 9699, 9799, 9899 y 9999",
                                "Limpiar Materia Prima Pendientes",
                                "Importar insumos",
                                "Limpiar ProPresea",
                                "Importar cod_aut_para_sonder.txt",
                            ],
                            "Limpiar Pedidos Stock falló"
                        )
                    
                else:
                    omitir_tareas(
                        [
                            "Importar presu_equ",
                            "Limpiar Pedidos Stock",
                            "Importar enc_ped_cli",
                            "Importar enc_plani",
                            "Importar deta_ped_show",
                            "Importar deta_ped_cli",
                            "Importar presup_enca",
                            "Importar deta_ped_cli_1",
                            "Limpiar pedprod",
                            "Importar pedido_produc",
                            "Eliminar Pedidos Equipos Presea",
                            "Importar ped_equ",
                            "Importar ped_muestra",
                            "Ingresar Registros en pedidos 9699, 9799, 9899 y 9999",
                            "Limpiar Materia Prima Pendientes",
                            "Importar insumos",
                            "Limpiar ProPresea",
                            "Importar cod_aut_para_sonder.txt",
                        ],
                        "Limpiar Pedidos Encabezado falló"
                    )

            else:
                omitir_tareas(
                    [
                        "Importar stock2",
                        "Importar stock1",
                        "Limpiar Pedidos Encabezado",
                        "Importar presu_equ",
                        "Limpiar Pedidos Stock",
                        "Importar enc_ped_cli",
                        "Importar enc_plani",
                        "Importar deta_ped_show",
                        "Importar deta_ped_cli",
                        "Importar presup_enca",
                        "Importar deta_ped_cli_1",
                        "Limpiar pedprod",
                        "Importar pedido_produc",
                        "Eliminar Pedidos Equipos Presea",
                        "Importar ped_equ",
                        "Importar ped_muestra",
                        "Ingresar Registros en pedidos 9699, 9799, 9899 y 9999",
                        "Limpiar Materia Prima Pendientes",
                        "Importar insumos",
                        "Limpiar ProPresea",
                        "Importar cod_aut_para_sonder.txt",
                    ],
                    "Limpiar Stock Show falló"
                )

        else:
            omitir_tareas(
                [
                    "Limpiar Stock Show",
                    "Importar stock2",
                    "Importar stock1",
                    "Limpiar Pedidos Encabezado",
                    "Importar presu_equ",
                    "Limpiar Pedidos Stock",
                    "Importar enc_ped_cli",
                    "Importar enc_plani",
                    "Importar deta_ped_show",
                    "Importar deta_ped_cli",
                    "Importar presup_enca",
                    "Importar deta_ped_cli_1",
                    "Limpiar pedprod",
                    "Importar pedido_produc",
                    "Eliminar Pedidos Equipos Presea",
                    "Importar ped_equ",
                    "Importar ped_muestra",
                    "Ingresar Registros en pedidos 9699, 9799, 9899 y 9999",
                    "Limpiar Materia Prima Pendientes",
                    "Importar insumos",
                    "Limpiar ProPresea",
                    "Importar cod_aut_para_sonder.txt",
                ],
                "Limpiar Stock Show 1 falló"
            )

        # ============================================================
        # RESULTADO FINAL DE LA TRANSACCION
        # ============================================================
        if tareas_fallidas:

            con_n.rollback()

            estado_transaccion = "ROLLBACK"

            logger.error(
                "ROLLBACK GENERAL | "
                "Se detectaron %d tarea(s) con error",
                len(tareas_fallidas)
            )

            print()
            print("=" * 60)
            print("ROLLBACK GENERAL")
            print("Se revirtieron todos los cambios porque hubo tareas con errores.")
            print("=" * 60)

        else:
            con_n.commit()

            estado_transaccion = "COMMIT"

            logger.info("COMMIT GENERAL | Todas las tareas finalizaron correctamente")

            print()
            print("=" * 60)
            print("COMMIT GENERAL")
            print("Todos los cambios fueron confirmados.")
            print("=" * 60)

    except Exception as exc:
        # =============================================================================
        # ERROR GENERAL
        # Los errores normales de cada tarea son capturados dentro de ejecutar_tarea().
        # Acá solamente deberían llegar errores estructurales.
        # =============================================================================

        detalle_traceback = traceback.format_exc()

        tareas_fallidas.append("ERROR GENERAL DEL PROCESO")

        errores.append(
            {
                "tarea": "ERROR GENERAL DEL PROCESO",
                "error": str(exc),
                "traceback": detalle_traceback
            }
        )

        # ====================================================
        # ROLLBACK GENERAL
        # ====================================================
        if con_n is not None:

            try:
                con_n.rollback()

                estado_transaccion = "ROLLBACK"

                logger.error(
                    "ROLLBACK GENERAL POR ERROR ESTRUCTURAL"
                )

            except Exception:
                estado_transaccion = "ERROR EN ROLLBACK"

                logger.exception(
                    "ERROR AL REALIZAR ROLLBACK GENERAL"
                )

        logger.error(
            "ERROR GENERAL DEL PROCESO\n%s",
            detalle_traceback
        )

        print()
        print("=" * 60)
        print("ERROR GENERAL DEL PROCESO")
        print("=" * 60)

    finally:
        # ====================================================
        # CERRAR CONEXION
        # ====================================================
        if con_n is not None:
            try:
                con_n.close()

            except Exception:
                logger.exception(
                    "ERROR AL CERRAR LA CONEXION"
                )

        segundos_total = perf_counter() - inicio_total

        # ====================================================
        # RESUMEN FINAL EN LOG
        # ====================================================
        logger.info(" ")

        logger.info(
            "FIN DEL PROCESO | %.2f segundos",
            segundos_total
        )

        logger.info(
            "RESULTADO TRANSACCION | %s",
            estado_transaccion
        )
        logger.info("========== GENERAL | ETAPA 1 | FIN | %s ==========", estado_transaccion)

        # ----------------------------------------------------
        # TAREAS FALLIDAS
        # ---------------------------------------------------

        logger.info(
            "TAREAS FALLIDAS: %d",
            len(tareas_fallidas)
        )

        for tarea in tareas_fallidas:
            logger.info(
                "FALLIDA | %s",
                tarea
            )

        # ----------------------------------------------------
        # TAREAS OMITIDAS
        # ----------------------------------------------------
        logger.info(
            "TAREAS OMITIDAS: %d",
            len(tareas_omitidas)
        )

        logger.info(" ")

        # ====================================================
        # RESUMEN FINAL EN CONSOLA
        # ====================================================
        print()
        print("=" * 60)
        print("PROCESO FINALIZADO")
        print(f"Tiempo total: {segundos_total:.2f} segundos")
        print(f"Transacción: {estado_transaccion}")
        print("=" * 60)

        # ====================================================
        # TAREAS FALLIDAS
        # ====================================================
        if tareas_fallidas:
            print()
            print(f"Tareas con error: {len(tareas_fallidas)}")

            for tarea in tareas_fallidas:
                print(f"  - {tarea}")

        else:
            print()
            print("Todas las tareas ejecutadas finalizaron correctamente.")

        # ====================================================
        # TAREAS OMITIDAS
        # ====================================================
        if tareas_omitidas:
            print()
            print(f"Tareas omitidas por dependencia: {len(tareas_omitidas)}")

            for tarea in tareas_omitidas:
                print(f"  - {tarea['tarea']}")

                print(f"    Motivo: {tarea['motivo']}")

        # ====================================================
        # TRACEBACKS DE LOS ERRORES
        # ====================================================
        if errores:
            print()
            print("=" * 60)
            print("TRACEBACK DE LOS ERRORES")
            print("=" * 60)

            for numero, error in enumerate(errores, start=1):
                print()
                print(f"{numero}. {error['tarea']}")

                print(f"Error: {error['error']}")

                print()
                print(error["traceback"])

    return 0 if estado_transaccion == "COMMIT" else 1


# 11. INICIO
# ============================================================

if __name__ == "__main__":

    codigo_salida = actualizar_pedidos()

    # Sin input para permitir que el panel espere al proceso sin bloquearse.
    # Revisar el log al terminar.

    sys.exit(codigo_salida)
