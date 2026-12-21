import argparse
import sys
import uuid
import pyodbc
import pandas as pd
import dbf
from pathlib import Path
from datetime import datetime

RUTA_ACCESS = Path(r"C:\Users\ADMIN\Documents\Ezequiel\Base_Access\gesinaN.mdb")
RUTA_SALIDA = Path(r"C:\Users\ADMIN\Documents\Ezequiel\Base_Access")
NOMBRE_ARCHIVO = "costos_pr.dbi"
ESTRUCTURA_DBF = """
    CODIGO C(16);
    COSTO N(16,5);
    COSSINMAT N(16,5);
    COSMATPRI N(16,5);
    ESTRUCTURA C(1);
    TIEM_MAQ N(12,5);
    CANT_PLAN N(10,0);
    CANT_CORT N(10,0);
    CANT_TALL N(10,0);
    CANT_CORLI N(10,0);
    CANT_ESTAM N(10,0)
"""

def consultar_access(consulta):

    disponibles = pyodbc.drivers()
    driver = next((d for d in ('Microsoft Access Driver (*.mdb, *.accdb)',
                              'Microsoft Access Driver (*.mdb)') if d in disponibles), None)
    if driver is None:
        raise RuntimeError('No hay un controlador ODBC de Access compatible con este ejecutable.')
    conexion = pyodbc.connect('DRIVER={{{}}};DBQ={};READONLY=1;'.format(driver, RUTA_ACCESS))

    try:
        cursor = conexion.cursor()
        cursor.execute(consulta)

        columnas = [col[0] for col in cursor.description]
        registros = cursor.fetchall()

        df = pd.DataFrame.from_records(
            registros,
            columns=columnas
        )

        return df

    finally:
        conexion.close()

def generar_dbi(df, estructura, ruta_archivo):

    ruta_archivo = Path(ruta_archivo)

    # Crear carpeta de salida si no existe
    ruta_archivo.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # Crear inicialmente un archivo DBF
    ruta_dbf = ruta_archivo.with_name(ruta_archivo.stem + "_" + uuid.uuid4().hex + ".dbf")

    # Definir la tabla DBF
    tabla = dbf.Table(
        str(ruta_dbf),
        estructura,
        dbf_type="db3",
        codepage="cp850"
    )

    # Abrir la tabla en modo escritura
    tabla.open(mode=dbf.READ_WRITE)

    try:

        # Obtener los campos en el orden del DBF
        campos = list(tabla.field_names)

        # Ordenar las columnas del DataFrame
        datos = df[campos]

        # Insertar los registros
        for fila in datos.itertuples(
            index=False,
            name=None
        ):

            registro = tuple(
                None if pd.isna(valor)
                else valor.date() if isinstance(valor, datetime)
                else valor
                for valor in fila
            )

            tabla.append(registro)

    except Exception:
        tabla.close()
        if ruta_dbf.exists():
            ruta_dbf.unlink()
        raise
    finally:
        tabla.close()

    # Cambiar la extensión de DBF a DBI
    ruta_dbf.replace(ruta_archivo)

    print(f"Archivo generado: {ruta_archivo}")
    print(f"Registros exportados: {len(df)}")

    return ruta_archivo

consulta = """
    SELECT
        PRENDAS.cod_presea AS CODIGO,
        PRENDAS.cod_alfa,
        Sum(
            (materiales_necesarios.cantidad + materiales_necesarios.desperdicio)
            * materiales_necesarios.ultimo_precio
        ) AS costo,
        Sum(
            IIf(
                materiales_necesarios.cod_material = '022'
                OR materiales_necesarios.cod_material = '098',
                materiales_necesarios.cantidad * materiales_necesarios.ultimo_precio,
                0
            )
        ) AS CosSinMat,
        (costo - CosSinMat) AS CosMatPri,
        IIf(
            PRENDAS.completo = 1 OR PRENDAS.cost_ok = 1,
            'C',
            'I'
        ) AS estructura,
        Sum(
            IIf(
                materiales_necesarios.cod_material = '022'
                AND materiales_necesarios.cod_sub_material = '001',
                materiales_necesarios.cantidad,
                0
            )
        ) AS Tiem_maq,
        IIf(IsNull(CortePlanList.plani), 0, CortePlanList.plani) AS cant_plan,
        stock_produccion.cant_corte AS cant_cort,
        (stock_produccion.cant_taller + stock_produccion.cant_cordoba) AS cant_tall,
        stock_produccion.cant_vancini AS Cant_corli,
        (stock_produccion.cant_espindola + stock_produccion.cant_capital) AS cant_estam
    FROM
        (
            (
                materiales_necesarios
                INNER JOIN PRENDAS
                    ON  materiales_necesarios.cod_producto = PRENDAS.cod_producto
                    AND materiales_necesarios.cod_modelo   = PRENDAS.cod_modelo
                    AND materiales_necesarios.cod_tela     = PRENDAS.cod_tela
                    AND materiales_necesarios.cod_talle    = PRENDAS.cod_talle
                    AND materiales_necesarios.cod_color    = PRENDAS.cod_color
                    AND materiales_necesarios.letra        = PRENDAS.letra
            )
            LEFT JOIN CortePlanList
                ON  PRENDAS.cod_producto = CortePlanList.cod_producto
                AND PRENDAS.cod_modelo   = CortePlanList.cod_modelo
                AND PRENDAS.cod_tela     = CortePlanList.cod_tela
                AND PRENDAS.cod_talle    = CortePlanList.cod_talle
                AND PRENDAS.cod_color    = CortePlanList.cod_color
        )
        LEFT JOIN stock_produccion
            ON  PRENDAS.cod_producto = stock_produccion.cod_producto
            AND PRENDAS.cod_modelo   = stock_produccion.cod_modelo
            AND PRENDAS.cod_tela     = stock_produccion.cod_tela
            AND PRENDAS.cod_talle    = stock_produccion.cod_talle
            AND PRENDAS.cod_color    = stock_produccion.cod_color
    WHERE
        PRENDAS.cod_presea IS NOT NULL
        AND PRENDAS.linea <> 'EQUIPOS'
        AND PRENDAS.cod_presea <> 'EMPTY'
    GROUP BY
        PRENDAS.cod_presea,
        PRENDAS.cod_alfa,
        PRENDAS.completo,
        PRENDAS.cost_ok,
        CortePlanList.plani,
        stock_produccion.cant_corte,
        stock_produccion.cant_taller,
        stock_produccion.cant_cordoba,
        stock_produccion.cant_vancini,
        stock_produccion.cant_espindola,
        stock_produccion.cant_capital
"""

def main():
    global RUTA_ACCESS, RUTA_SALIDA, NOMBRE_ARCHIVO
    parser = argparse.ArgumentParser(description='Generar DBI Costos PR')
    parser.add_argument('--base', type=Path, default=RUTA_ACCESS)
    parser.add_argument('--salida', type=Path, default=RUTA_SALIDA)
    parser.add_argument('--nombre', default=NOMBRE_ARCHIVO)
    args = parser.parse_args()
    RUTA_ACCESS, RUTA_SALIDA, NOMBRE_ARCHIVO = args.base, args.salida, args.nombre
    if not RUTA_ACCESS.is_file():
        raise FileNotFoundError('No existe la base: {}'.format(RUTA_ACCESS))
    if Path(NOMBRE_ARCHIVO).name != NOMBRE_ARCHIVO or not NOMBRE_ARCHIVO.lower().endswith('.dbi'):
        raise ValueError('Indicá un nombre .dbi sin carpetas.')
    print('Consultando Access: {}'.format(RUTA_ACCESS), flush=True)
    costos1 = consultar_access(consulta)
    
    costos2 = costos1[['CODIGO', 
                       'costo', 
                       'CosMatPri', 
                       'CosSinMat', 
                       'estructura', 
                       'cant_plan', 
                       'cant_tall', 
                       'Tiem_maq', 
                       'Cant_corli', 
                       'cant_cort', 
                       'cant_estam']].rename(
                                        columns={
                                            'CODIGO' : 'CODIGO', 
                                            'costo' : 'COSTO', 
                                            'CosSinMat' : 'COSSINMAT', 
                                            'CosMatPri' : 'COSMATPRI', 
                                            'estructura' : 'ESTRUCTURA',
                                            'Tiem_maq' : 'TIEM_MAQ', 
                                            'cant_plan' : 'CANT_PLAN', 
                                            'cant_cort' : 'CANT_CORT', 
                                            'cant_tall' : 'CANT_TALL', 
                                            'Cant_corli' : 'CANT_CORLI',
                                            'cant_estam' : 'CANT_ESTAM' 
                                        }
                                    )
    
    generar_dbi(
        df=costos2,
        estructura=ESTRUCTURA_DBF,
        ruta_archivo=RUTA_SALIDA / NOMBRE_ARCHIVO
    )

    return 0

if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print('ERROR | Generar DBI Costos PR | {}'.format(exc), flush=True)
        sys.exit(1)
