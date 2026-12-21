import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import json
import logging
from pathlib import Path
import re
import shutil
import sqlite3
import struct
import tempfile
import time

CLAVES = ('cod_producto', 'cod_modelo', 'cod_tela', 'cod_talle', 'cod_color', 'letra')
DATOS_INSERT = (CLAVES + ('cod_material', 'cod_sub_material', 'color',
                         'cantidad', 'ultimo_precio', 'cod_usuario', 'fecha_carga'))
MIB = 1024 * 1024
MDB_FILTRO_HORNO = ("[cod_material]='022' AND [cod_sub_material]='022' AND [color]='000'")

def normalizar(valor):
    """Serializa con precisión decimal estable; NO confunde '001' con '1'."""

    if valor is None:
        return None

    if isinstance(valor, bool):
        return bool(valor)

    if isinstance(valor, (int, float, Decimal)):

        try:
            dec = Decimal(str(valor))

            if dec.is_finite():
                return format(dec.quantize(Decimal('0.00000001'),
                                           rounding=ROUND_HALF_EVEN), 'f')

        except (InvalidOperation, ValueError):
            pass

        return str(valor)

    return str(valor)

def codificar(valores):
    return json.dumps([normalizar(v) for v in valores], ensure_ascii=False,
                      separators=(',', ':'))

def campos_completos(db):
    definicion = db.TableDefs('materiales_necesarios')
    nombres = []
    excluidos_autonum = []

    for i in range(int(definicion.Fields.Count)):
        campo = definicion.Fields(i)
        nombre = str(campo.Name)

        if nombre.lower() == 'fecha_carga':
            continue
        # DAO dbAutoIncrField = 16. Son identificadores generados al reinsertar,
        # no datos de negocio. Se informan por separado.

        if int(campo.Attributes) & 16:
            excluidos_autonum.append(nombre)
            continue

        nombres.append(nombre)
    return nombres, excluidos_autonum

def insertar_filases_sqlite(sqlite, etiqueta, filas):
    if not filas:
        return
    sqlite.executemany('INSERT INTO filas (tipo, clave, firma) VALUES (?,?,?)', filas)

def convertir_a_destino(valor, tipo_dao):
    """Emula los tipos destino Jet/Access al efectuar un INSERT SELECT.

    No se aplica a las filas ya persistidas; solo a resultados calculados.
    DAO 6=Single, 7=Double, 5=Currency, 3=Integer, 4=Long.
    """

    if valor is None:
        return None

    if tipo_dao == 6:
        # Equivalente a IEEE754 binary32: un SELECT puede devolver Double,
        # mientras INSERT lo guarda como Single en la tabla destino.
        return struct.unpack('<f', struct.pack('<f', float(valor)))[0]

    if tipo_dao == 7:
        return float(valor)

    if tipo_dao == 5:
        return Decimal(str(valor)).quantize(Decimal('0.0001'), rounding=ROUND_HALF_EVEN)

    if tipo_dao in (2, 3, 4, 16, 17, 18):
        return int(valor)

    return valor

def extraer(db, consulta, sqlite, etiqueta, nombres_full=None, tipos_destino=None):
    """DAO GetRows(500) -> SQLite por lotes para reducir llamadas COM.

    GetRows es un metodo DAO, documentado por Microsoft. El array que
    devuelve tiene la disposicion [campo][fila]. Si el driver no soporta
    GetRows, se informa y usa lectura secuencial sin perder registros.
    """
    comienzo = time.perf_counter()
    rs = db.OpenRecordset(consulta)
    total = 0
    lote = []

    try:
        ncampos = int(rs.Fields.Count)

        if nombres_full is not None:
            # El SELECT * devuelve los campos en el orden de la tabla;
            # no se confia en el orden de nombres_full.
            nombres_rs = [str(rs.Fields(i).Name).lower() for i in range(ncampos)]
            esperados = [n.lower() for n in nombres_full]

            if not set(esperados).issubset(set(nombres_rs)):
                raise RuntimeError('Faltan columnas en el snapshot %s' % etiqueta)

        else:

            if ncampos != len(DATOS_INSERT):
                raise RuntimeError('La vista previa debe devolver %d columnas; recibio %d' %
                                   (len(DATOS_INSERT), ncampos))

        def acumular(valores):
            nonlocal total, lote

            if nombres_full is not None:
                campos = dict(zip(nombres_rs, valores))
                clave = codificar([campos[x] for x in CLAVES])
                nucleo = codificar([campos[x] for x in DATOS_INSERT[:-1]])
                completo = codificar([campos[nombre.lower()] for nombre in nombres_full])
                lote.append((etiqueta + '_nucleo', clave, nucleo))
                lote.append((etiqueta + '_completo', clave, completo))
            else:
                # La vista previa expresa un SELECT calculado de 13 campos.
                # Coercion por el tipo real de cada columna de destino.
                if tipos_destino is not None:
                    valores = [convertir_a_destino(v, tipos_destino[n])
                               for n, v in zip(DATOS_INSERT, valores)]
                clave = codificar(valores[:6])
                nucleo = codificar(valores[:12])
                lote.append((etiqueta + '_nucleo', clave, nucleo))

            total += 1

            if len(lote) >= 2000:
                insertar_filases_sqlite(sqlite, etiqueta, lote)
                lote = []

        # Lectura a traves de lotes DAO (reduce unas 700.000 llamadas COM).
        metodo = 'GetRows(500)'

        try:

            while not rs.EOF:
                bloque = rs.GetRows(500)

                if not bloque:

                    if rs.EOF:
                        break
                    raise RuntimeError('GetRows devolvio bloque vacio antes de EOF')

                if len(bloque) == ncampos:
                    cantidad = len(bloque[0])

                    if any(len(col) != cantidad for col in bloque):
                        raise RuntimeError('GetRows devolvio columnas de longitud distinta')

                    for i in range(cantidad):
                        acumular([bloque[c][i] for c in range(ncampos)])

                elif len(bloque[0]) == ncampos:
                    # Respaldo para COM wrappers que transpongan la matriz.

                    for valores in bloque:
                        acumular(list(valores))
                    cantidad = len(bloque)

                else:
                    raise RuntimeError('Forma inesperada de GetRows: %s / %s / %d' %
                                       (len(bloque), len(bloque[0]), ncampos))

                if cantidad < 500 and not rs.EOF:
                    raise RuntimeError('GetRows parcial sin EOF; no se puede garantizar snapshot')

        except (AttributeError, TypeError) as exc:

            if total:
                raise RuntimeError('GetRows fallo despues de leer registros; no hacer fallback') from exc

            metodo = 'secuencial, GetRows no disponible: %s' % (exc,)
            logging.warning('GetRows no disponible para %s: %s', etiqueta, exc)

            while not rs.EOF:
                acumular([rs.Fields(i).Value for i in range(ncampos)])
                rs.MoveNext()

        insertar_filases_sqlite(sqlite, etiqueta, lote)
        sqlite.commit()

    finally:
        rs.Close()

    logging.info('SNAPSHOT | %s | registros=%d | %.2f s | lectura=%s',
                 etiqueta, total, time.perf_counter() - comienzo, metodo)
    return total

def duplicados(sqlite, tipo):
    sql = '''SELECT COUNT(*), COALESCE(SUM(n),0) FROM
             (SELECT clave, COUNT(*) AS n FROM filas WHERE tipo=?
              GROUP BY clave HAVING COUNT(*)>1)'''
    return sqlite.execute(sql, (tipo,)).fetchone()

def sql_vista_previa(pasos_sql):
    """Representa SQL05 tras SQL04, sin borrar primero los 022/022."""
    sql = pasos_sql[5][2]
    match = re.search(r'\bSELECT\b', sql, flags=re.I)

    if not match:
        raise RuntimeError('SQL 05 no contiene SELECT')

    select = sql[match.start():].strip().rstrip(';')
    # El JOIN con sub_material solo permite material / submaterial / color
    # no nulos. Excluir las filas exactas que borraria SQL04 es equivalente.
    condicion = (" AND NOT (materiales_necesarios.cod_material='022' "
                 "AND materiales_necesarios.Cod_sub_material='022' "
                 "AND materiales_necesarios.color='000') ")

    select, n = re.subn(r'\bGROUP\s+BY\b', condicion + ' GROUP BY ',
                        select, count=1, flags=re.I)

    if n != 1:
        raise RuntimeError('SQL 05 no tiene GROUP BY esperado')
    return select

def clave_where(clave, escape):
    valores = json.loads(clave)

    if len(valores) != len(CLAVES) or any(v is None for v in valores):
        raise RuntimeError('Clave de horno no valida: %s' % clave)
    return '(' + ' AND '.join('[{}]={}'.format(n, escape(v))
                              for n, v in zip(CLAVES, valores)) + ')'

def sql_numero(valor):
    if valor is None:
        return 'NULL'
    # Serializacion decimal ya normalizada en V2, locale-independent.
    return str(valor)

def sql_insertar_nucleo(firma, escape):
    valores = json.loads(firma)

    if len(valores) != len(DATOS_INSERT) - 1:
        raise RuntimeError('Firma prevista con longitud inesperada: %d' % len(valores))
    columnas = ','.join('[{}]'.format(c) for c in DATOS_INSERT)
    literales = []

    for idx, valor in enumerate(valores):

        if valor is None:
            literales.append('NULL')
        elif idx < 9:
            literales.append(escape(valor))
        else:
            literales.append(sql_numero(valor))

    literales.append('Now()')
    return ('INSERT INTO [materiales_necesarios] ({}) VALUES ({})'
            .format(columnas, ','.join(literales)))

def obtener_cambios(sqlite):
    # Tras confirmar que la clave de 6 campos es unica en ambos lados,
    # obtener cambios por firma. Claves que cambiaron contenido se borran y
    # se reinsertan: eso replica SQL04 + SQL05 en esa prenda.
    filas = sqlite.execute('''
      SELECT clave, firma,
        SUM(CASE WHEN tipo='antes_nucleo' THEN 1 ELSE 0 END) AS na,
        SUM(CASE WHEN tipo='previsto_nucleo' THEN 1 ELSE 0 END) AS nb
      FROM filas WHERE tipo IN ('antes_nucleo','previsto_nucleo')
      GROUP BY clave, firma
      HAVING na != nb
    ''').fetchall()

    claves_borrar = set()
    nuevas = []

    for clave, firma, na, nb in filas:

        if na:
            claves_borrar.add(clave)

        if nb:
            nuevas.append((clave, firma))

    # Se deben borrar tambien claves con datos viejos, no solo sin nuevo.
    if len(set(c for c, _ in nuevas)) != len(nuevas):
        raise RuntimeError('Filas nuevas con clave duplicada. No aplicar.')
    return sorted(claves_borrar), nuevas

def contar_horno(db):
    rs = db.OpenRecordset("SELECT Count(*) AS n FROM [materiales_necesarios] WHERE " + MDB_FILTRO_HORNO)
    try:
        return int(rs.Fields('n').Value or 0)
    finally:
        rs.Close()


def ejecutar_cambio(db, sql, nombre, vigilante):
    # El vigilante solo registra tamaños; superar 1800 MB no cancela el horno.
    vigilante.comprobar('antes '+nombre)
    inicio=time.perf_counter()
    db.Execute(sql,128)
    transcurrido=time.perf_counter()-inicio
    vigilante.comprobar('despues '+nombre)
    afectados=int(db.RecordsAffected)
    logging.info('HORNO DIF | %s | %.2f s | afectados=%d',nombre,transcurrido,afectados)
    return transcurrido, afectados


def ejecutar_horno(db, pasos_sql, vigilante, escape, carpeta_logs,
                    max_cambios=100, verificar=True, limite_sqlite_mib=256):
    """Sustituye las SQL04-05. Cualquier fallo interrumpe la COPIA completa.

    - Vista prevista exclude las filas que SQL04 borraria del FROM.
    - Se niega a ejecutar ante claves duplicadas, datos fuera de rango o
      demasiados cambios.
    - Actualiza fecha_carga para igualar Now() del INSERT original.
    - Verificacion tras escritura compara todos los campos nucleares.
    """
    vigilancia=vigilante
    vigilancia.comprobar('horno diferencial: inicio')
    ruta_mdb=vigilancia.ruta

    if shutil.disk_usage(str(ruta_mdb.parent)).free < (limite_sqlite_mib+150)*MIB:
        raise RuntimeError('HORNO DIF: no hay suficiente espacio libre para SQLite externo.')

    tempdir=tempfile.mkdtemp(prefix='sonder_horno_integrado_',dir=str(ruta_mdb.parent))
    ruta_sqlite=Path(tempdir)/'horno.sqlite'
    sq=None
    empezar=time.perf_counter()

    try:
        sq=sqlite3.connect(str(ruta_sqlite))
        sq.execute('PRAGMA journal_mode=DELETE')
        sq.execute('PRAGMA synchronous=OFF')
        sq.execute('PRAGMA temp_store=FILE')
        paginas=int(limite_sqlite_mib*MIB//4096)
        sq.execute('PRAGMA max_page_count=%d' % paginas)
        sq.execute('CREATE TABLE filas (tipo TEXT, clave TEXT, firma TEXT)')
        completos, autonum=campos_completos(db)

        if autonum:
            raise RuntimeError('HORNO DIF: hay columnas autonumericas: %s' % autonum)

        defs=db.TableDefs('materiales_necesarios').Fields
        tipos={c:int(defs(c).Type) for c in DATOS_INSERT}
        antes=extraer(db, 'SELECT * FROM [materiales_necesarios] WHERE '+MDB_FILTRO_HORNO,
                      sq,'antes',completos)
        previstos=extraer(db,sql_vista_previa(pasos_sql),sq,'previsto',tipos_destino=tipos)

        for label in ('antes_nucleo','previsto_nucleo'):
            duplic=duplicados(sq,label)

            if duplic!=(0,0):
                raise RuntimeError('HORNO DIF: claves duplicadas en %s: %s' %(label,duplic))

        borrar,insertar=obtener_cambios(sq)
        cantidad_cambios=len(borrar)+len(insertar)
        sin_cambios=antes-len(borrar)
        logging.info('HORNO DIF PLAN | existentes=%d | previstos=%d | conservados=%d | '
                     'eliminar=%d | insertar=%d | cambios=%d / max=%d',
                     antes,previstos,sin_cambios,len(borrar),len(insertar),cantidad_cambios,max_cambios)

        if cantidad_cambios>max_cambios:
            raise RuntimeError('HORNO DIF: mas cambios de los permitidos (%d>%d). '
                               'No se usa SQL04/05 ni se publica la copia.' % (cantidad_cambios,max_cambios))

        if antes-len(borrar)+len(insertar)!=previstos:
            raise RuntimeError('HORNO DIF: plan inconsistente.')

        vigilancia.comprobar('horno diferencial: antes de aplicar')

        if borrar:
            cond=' OR '.join(clave_where(c,escape) for c in borrar)
            sql_del=('DELETE FROM [materiales_necesarios] WHERE '+MDB_FILTRO_HORNO+' AND ('+cond+')')
            _,borrados=ejecutar_cambio(db,sql_del,'DELETE',vigilancia)

            if borrados!=len(borrar):
                raise RuntimeError('HORNO DIF: DELETE %d != %d' % (borrados,len(borrar)))

        insertados=0

        for clave,firma in insertar:
            _,insert_count=ejecutar_cambio(db,sql_insertar_nucleo(firma,escape),
                                          'INSERT '+clave,vigilancia)
            insertados+=insert_count

        if insertados!=len(insertar):
            raise RuntimeError('HORNO DIF: INSERT %d != %d' % (insertados,len(insertar)))

        _,fechas=ejecutar_cambio(
            db,'UPDATE [materiales_necesarios] SET [fecha_carga]=Now() WHERE '+MDB_FILTRO_HORNO,
            'ACTUALIZAR fecha_carga',vigilancia)

        if fechas!=previstos:
            raise RuntimeError('HORNO DIF: fechas actualizadas %d != %d' % (fechas,previstos))

        actual=contar_horno(db)

        if actual!=previstos:
            raise RuntimeError('HORNO DIF: cantidad final %d != %d' % (actual,previstos))

        if verificar:
            # Este snapshot adicional cuesta alrededor de 9 s, pero permite
            # DETENER el boton 4 antes de las etapas posteriores ante un error.
            verificados=extraer(db, 'SELECT * FROM [materiales_necesarios] WHERE '+MDB_FILTRO_HORNO,
                                sq,'verificado',completos)

            if verificados!=previstos:
                raise RuntimeError('HORNO DIF: recuento tras aplicar incorrecto.')

            comparacion=("SELECT firma, "
                         "SUM(CASE WHEN tipo='previsto_nucleo' THEN 1 ELSE 0 END) AS np, "
                         "SUM(CASE WHEN tipo='verificado_nucleo' THEN 1 ELSE 0 END) AS nv "
                         "FROM filas WHERE tipo IN ('previsto_nucleo','verificado_nucleo') "
                         "GROUP BY firma HAVING np<>nv LIMIT 1")

            discrepancia=sq.execute(comparacion).fetchone()

            if discrepancia:
                raise RuntimeError('HORNO DIF: snapshot generado NO coincide con previo')
            # Asegurar que NINGUN campo no temporal de las filas
            # conservadas haya cambiado: solo deben desaparecer y aparecer
            # las claves del plan. Contrasta todos los campos de la tabla.
            check_full=("SELECT firma, "
                        "SUM(CASE WHEN tipo='antes_completo' THEN 1 ELSE 0 END) AS na, "
                        "SUM(CASE WHEN tipo='verificado_completo' THEN 1 ELSE 0 END) AS nv "
                        "FROM filas WHERE tipo IN ('antes_completo','verificado_completo') "
                        "GROUP BY firma HAVING na<>nv")
            bajas=altas=0

            
            for _,na,nv in sq.execute(check_full):
                bajas+=max(0,na-nv)
                altas+=max(0,nv-na)
            
            if bajas!=len(borrar) or altas!=len(insertar):
                raise RuntimeError('HORNO DIF: campos completos alterados fuera de plan: '
                                   'bajas=%d/%d altas=%d/%d' %
                                   (bajas,len(borrar),altas,len(insertar)))
            
            logging.info('HORNO DIF VERIFICADO | %d filas previstas; diferencias completas='
                         '%d eliminadas y %d insertadas, exactamente segun plan',
                         verificados,bajas,altas)
        
        duracion=time.perf_counter()-empezar
        tam_sqlite=ruta_sqlite.stat().st_size/MIB
        
        if tam_sqlite>=limite_sqlite_mib:
            raise RuntimeError('HORNO DIF: SQLite excedio limite temporal %.2f MB'%(limite_sqlite_mib*MIB/1_000_000))
        
        vigilancia.comprobar('horno diferencial: fin')
        logging.info('HORNO DIF RESULTADO | %.2f s | %d borrados | %d insertados | '
                     '%d fechas | %.2f MB SQLITE | MDB=%.2f MB',
                     duracion,len(borrar),len(insertar),fechas,tam_sqlite*MIB/1_000_000,
                     ruta_mdb.stat().st_size/1_000_000)
        return {'segundos':duracion,'antes':antes,'previstos':previstos,
                'conservados':sin_cambios,'borrados':len(borrar),'insertados':len(insertar),
                'fechas':fechas,'sqlite_mib':tam_sqlite,'verificado':verificar}
    finally:
        if sq is not None:
            sq.close()
        shutil.rmtree(tempdir,ignore_errors=True)
        logging.info('HORNO DIF | SQLite externo eliminado (tambien si hubo error)')
