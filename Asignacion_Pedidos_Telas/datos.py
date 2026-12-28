import configparser
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
CAMPOS = ('cod_material', 'cod_sub', 'cod_color', 'partida', 'nro_pedido')
HIST = CAMPOS[:4] + ('nro_pedido_viejo', 'nro_pedido_nuevo', 'ultima_actualizacion', 'usuario')
TABLA = 'asign_pedido_tela'


def motor():
    import win32com.client
    for version in ('120', '36'):
        try:
            return win32com.client.Dispatch('DAO.DBEngine.' + version)
        except Exception:
            continue
    raise RuntimeError('No se encontró DAO de 32 bits para Access.')


def leer_configuracion(ruta):
    contenido = ruta.read_bytes()
    if contenido.startswith((b'\xff\xfe', b'\xfe\xff')):
        texto = contenido.decode('utf-16')
    else:
        try:
            texto = contenido.decode('utf-8-sig')
        except UnicodeDecodeError:
            # El Bloc de notas clásico usa ANSI en Windows en español.
            texto = contenido.decode('cp1252')
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(texto, source=str(ruta))
    return cfg


@contextmanager
def conexion():
    cfg = leer_configuracion(BASE / 'configuracion.ini')
    rutas = [BASE / cfg['ACCESS'][k] for k in ('ruta_mdb', 'ruta_mdb_auditoria')]
    for ruta in rutas:
        if not ruta.is_file():
            raise FileNotFoundError('Revisá configuracion.ini. Falta ' + str(ruta))
    if rutas[0].samefile(rutas[1]):
        raise ValueError('Stock y auditoría requieren archivos distintos.')
    engine = motor()
    ws = engine.Workspaces.Item(0)
    db = ws.OpenDatabase(str(rutas[0]))
    try:
        aud = ws.OpenDatabase(str(rutas[1]))
        try:
            if TABLA not in nombres(aud.TableDefs):
                columnas = ', '.join('[{}] {}'.format(k, 'DATETIME' if k == 'ultima_actualizacion'
                                                      else 'TEXT(255)') for k in HIST)
                aud.Execute('CREATE TABLE [{}] ({})'.format(TABLA, columnas), 128)
            yield ws, db, aud
        finally:
            aud.Close()
    finally:
        db.Close()


def nombres(coleccion):
    return {coleccion.Item(i).Name.lower() for i in range(coleccion.Count)}


def esquema(db):
    tablas = nombres(db.TableDefs)
    tabla = next((t for t in ('stock_materiaprima', 'stock_materia_prima') if t in tablas), None)
    if not tabla:
        raise ValueError('No se encontró la tabla de stock.')
    campos = db.TableDefs.Item(tabla).Fields
    disponibles = nombres(campos)
    cols = list(CAMPOS)
    if 'cod_material' not in disponibles:
        cols[0] = 'cod_materia'
    if set(cols) - disponibles:
        raise ValueError('Faltan campos en stock: ' + str(set(cols) - disponibles))
    return tabla, cols, [campos.Item(c).Type for c in cols]


def condicion(cols, valores):
    partes, params = [], {}
    for i, (col, valor) in enumerate(zip(cols, valores)):
        clave = 'valor' + str(i)
        if valor is None:
            partes.append('[{}] IS NULL'.format(col))
        else:
            partes.append('[{}] = [{}]'.format(col, clave))
            params[clave] = valor
    return ' AND '.join(partes) or '1=1', params


def consulta(db, sql, params):
    q = db.CreateQueryDef('', sql)
    for nombre, valor in params.items():
        q.Parameters.Item(nombre).Value = valor
    return q


def leer(db, sql, params):
    q = consulta(db, sql, params)
    rs = q.OpenRecordset(4)  # dbOpenSnapshot
    try:
        campos = [rs.Fields.Item(i) for i in range(rs.Fields.Count)]
        while not rs.EOF:
            yield tuple(c.Value for c in campos)
            rs.MoveNext()
    finally:
        rs.Close()


def buscar_en_hilo(filtros):
    # DAO necesita inicialización COM propia en cada hilo de trabajo.
    import pythoncom
    pythoncom.CoInitialize()
    try:
        return buscar(filtros)
    finally:
        pythoncom.CoUninitialize()


def condiciones_busqueda(cols, tipos, filtros):
    partes, params = [], {}
    for col, tipo, texto in zip(cols[:4], tipos, filtros):
        if not texto.strip():
            continue
        valores = [v.strip() for v in texto.split(',') if v.strip()]
        if not valores:
            raise ValueError('Ingresá al menos un valor en ' + col)
        if tipo not in (10, 12):
            try:
                valores = [int(v) for v in valores]
            except ValueError:
                raise ValueError('El campo {} requiere números enteros.'.format(col))
        referencias = []
        for valor in dict.fromkeys(valores):
            nombre = 'filtro' + str(len(params))
            params[nombre] = valor
            referencias.append('[' + nombre + ']')
        partes.append('[{}] IN ({})'.format(col, ','.join(referencias)))
    return ' AND '.join(partes) or '1=1', params


def buscar(filtros):
    with conexion() as (_, db, aud):
        tabla, cols, tipos = esquema(db)
        disponibles = nombres(db.TableDefs.Item(tabla).Fields)
        faltantes = {'ancho', 'baño', 'stock_aduanero', 'tubos'} - disponibles
        if faltantes:
            raise ValueError('Faltan campos en {}: {}'.format(tabla, ', '.join(sorted(faltantes))))
        where, params = condiciones_busqueda(cols, tipos, filtros)
        # Los cinco primeros campos conservan el formato usado al guardar.
        campos = ','.join('[{}]'.format(c) for c in cols + ['Ancho', 'baño'])
        suma = '([stock_aduanero] + [tubos])'
        campos += ', IIf({0} > 0, {0}, 0) AS [peso_st]'.format(suma)
        grupos = ', '.join('[{}] ASC'.format(c) for c in cols[:3])
        sql = (f'SELECT {campos} FROM [{tabla}] WHERE [stock_aduanero] > 0 AND ({where}) '
               f'ORDER BY {grupos}, [partida] DESC')
        return list(leer(db, sql, params)), tipos[-1]


def historial():
    with conexion() as (_, db, aud):
        return list(leer(aud, 'SELECT TOP 500 {} FROM [{}] ORDER BY ultima_actualizacion DESC'
                         .format(','.join(HIST), TABLA), {}))


def pedido(texto, tipo):
    if not texto.isascii() or not texto.isdigit():
        raise ValueError('Ingresá un número de pedido válido.')
    return texto if tipo in (10, 12) else int(texto)


def ejecutar(db, sql, params):
    q = consulta(db, sql, params)
    q.Execute(128)  # dbFailOnError
    if q.RecordsAffected != 1:
        raise ValueError('Registro duplicado o modificado. Volvé a buscar las partidas.')


def guardar(filas, nuevo, usuario):
    with conexion() as (ws, db, aud):
        tabla, cols, tipos = esquema(db)
        if not db.Transactions or not aud.Transactions:
            raise RuntimeError('Las dos bases deben admitir transacciones DAO.')
        aplicar(ws, db, aud, tabla, cols, filas, nuevo, usuario)


def aplicar(ws, db, aud, tabla, cols, filas, nuevo, usuario):
    # La transacción del Workspace incluye las dos MDB abiertas en él.
    ws.BeginTrans()
    try:
        for fila in filas:
            if fila[-1] == nuevo:
                continue
            where, params = condicion(cols, fila)
            ejecutar(db, 'UPDATE [{}] SET [nro_pedido]=[pedidoNuevo] WHERE {}'.format(tabla, where),
                     dict(params, pedidoNuevo=nuevo))
            clave, valores = condicion(cols[:4], fila[:4])
            actual = list(leer(db, 'SELECT nro_pedido FROM [{}] WHERE {}'.format(tabla, clave), valores))
            if actual != [(nuevo,)]:
                raise ValueError('Partida ambigua o pedido incompatible: {}'.format(fila[3]))
            registro = [None if x is None or x == '' else str(x) for x in (*fila, nuevo)]
            registro.extend([datetime.now(), usuario])
            args = {'dato'+str(i): v for i, v in enumerate(registro)}
            sql = 'INSERT INTO [{}] ({}) VALUES ({})'.format(
                TABLA, ','.join(HIST), ','.join('[{}]'.format(k) for k in args))
            ejecutar(aud, sql, args)
        ws.CommitTrans(1)
    except Exception:
        ws.Rollback()
        raise
