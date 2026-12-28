"""Pruebas locales de la lógica de lote sin tocar Access."""
import sqlite3
import unittest
from unittest.mock import patch
import re
import datos


class Lote(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE stock (' + ','.join(datos.CAMPOS) + ')')
        self.db.execute('CREATE TABLE asign_pedido_tela (' + ','.join(datos.HIST) + ')')
        self.filas = [('001', '02', '03', 1, None), ('001', '02', '03', 2, 123)]
        self.db.executemany('INSERT INTO stock VALUES (?,?,?,?,?)', self.filas)
        self.db.commit()

    def BeginTrans(self):
        self.db.execute('BEGIN')

    def Rollback(self):
        self.db.rollback()

    def CommitTrans(self, flags):
        self.db.commit()

    def aplicar(self):
        def query(db, sql, args):
            sql = re.sub(r'\[(valor\d+|dato\d+|pedidoNuevo)\]', r':\1', sql)
            return db.execute(sql, args)

        def ejecutar(*args):
            if query(*args).rowcount != 1:
                raise ValueError()

        with patch.object(datos, 'leer', query), patch.object(datos, 'ejecutar', ejecutar):
            datos.aplicar(self, self.db, self.db, 'stock', datos.CAMPOS, self.filas, 456, 'operador')

    def test_cambios(self):
        self.aplicar()
        self.assertEqual(self.db.execute('SELECT nro_pedido FROM stock').fetchall(), [(456,), (456,)])
        self.assertEqual(self.db.execute('SELECT cod_material,nro_pedido_viejo,nro_pedido_nuevo,usuario '
                                         'FROM asign_pedido_tela ORDER BY partida').fetchall(),
                         [('001', None, '456', 'operador'), ('001', '123', '456', 'operador')])

    def test_concurrencia(self):
        self.db.execute('UPDATE stock SET nro_pedido=321 WHERE partida=2')
        self.db.commit()
        with self.assertRaises(ValueError):
            self.aplicar()
        self.assertEqual(self.db.execute('SELECT nro_pedido FROM stock').fetchall(), [(None,), (321,)])
        self.assertFalse(self.db.execute('SELECT * FROM asign_pedido_tela').fetchall())

    def test_duplicado(self):
        self.db.execute('INSERT INTO stock SELECT * FROM stock WHERE partida=2')
        self.db.commit()
        with self.assertRaises(ValueError):
            self.aplicar()
        self.assertFalse(self.db.execute('SELECT * FROM asign_pedido_tela').fetchall())

    def test_fallo_auditoria(self):
        self.db.execute('DROP TABLE asign_pedido_tela')
        with self.assertRaises(sqlite3.OperationalError):
            self.aplicar()
        self.assertEqual(self.db.execute('SELECT * FROM stock').fetchall(), self.filas)

    def test_pedido(self):
        self.assertEqual(datos.pedido('00012', 10), '00012')
        self.assertEqual(datos.pedido('00012', 4), 12)
        with self.assertRaises(ValueError):
            datos.pedido('12a', 4)


class Filtros(unittest.TestCase):
    def test_listas_combinadas(self):
        sql, args = datos.condiciones_busqueda(
            datos.CAMPOS, [10, 10, 10, 4],
            ['001, 013,004,001', '02,03', '010,020', '00012, 13'])
        self.assertEqual(list(args.values()), ['001', '013', '004', '02', '03',
                                                '010', '020', 12, 13])
        self.assertEqual(sql.count(' IN '), 4)
        self.assertEqual(sql.count(' AND '), 3)
        self.assertNotIn('013', sql)

    def test_filtro_vacio_e_invalido(self):
        self.assertEqual(datos.condiciones_busqueda(datos.CAMPOS, [10]*4, ['']*4),
                         ('1=1', {}))
        with self.assertRaises(ValueError):
            datos.condiciones_busqueda(datos.CAMPOS, [10]*3+[4], ['', '', '', '12,x'])

    def test_buscar_campo_baño(self):
        esquema = ('stock_materiaprima', list(datos.CAMPOS), [10, 10, 10, 4, 4])
        with patch.object(datos, 'conexion') as conexion, patch.object(datos, 'esquema', return_value=esquema), \
                patch.object(datos, 'nombres', return_value={'ancho', 'baño', 'stock_aduanero', 'tubos'}), patch.object(datos, 'leer') as leer:
            conexion.return_value.__enter__.return_value = (None, conexion, None)
            datos.buscar([''] * 4)
            self.assertIn('[Ancho],[baño]', leer.call_args.args[1])

            sql = leer.call_args.args[1]
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.create_function('IIf', 3, lambda cond, si, no: si if cond else no)
        db.execute('CREATE TABLE stock_materiaprima (' + ','.join(datos.CAMPOS) +
                   ', Ancho, baño, stock_aduanero, tubos)')
        db.executemany('INSERT INTO stock_materiaprima (partida,stock_aduanero,tubos) VALUES (?,?,?)',
                       [(1, 10.5, 2), (2, -4, 1), (3, 5, -5), (4, None, 3), (5, -1, 4), (6, 0, 10)])
        self.assertEqual([(fila[3], fila[7]) for fila in db.execute(sql)], [(3, 0), (1, 12.5)])
        db.execute('DELETE FROM stock_materiaprima')
        db.executemany('INSERT INTO stock_materiaprima '
                       '(cod_material,cod_sub,cod_color,partida,stock_aduanero,tubos) VALUES (?,?,?,?,1,0)',
                       [('002','01','01',99), ('001','02','01',88), ('001','01','02',77),
                        ('001','01','01',9), ('001','01','01',12)])
        self.assertEqual([fila[3] for fila in db.execute(sql)], [12, 9, 77, 88, 99])


class Configuracion(unittest.TestCase):
    def test_rutas_con_acentos(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        ruta = r'C:\Producción\Año\gesinaN.mdb'
        texto = (';' + 'x'*240 + 'ón\r\n[ACCESS]\r\nruta_mdb = ' + ruta +
                 '\r\nruta_mdb_auditoria = Auditoría.mdb\r\n')
        with TemporaryDirectory() as carpeta:
            ini = Path(carpeta) / 'configuracion.ini'
            for formato in ('cp1252', 'utf-8', 'utf-8-sig', 'utf-16'):
                with self.subTest(formato=formato):
                    original = texto.encode(formato)
                    ini.write_bytes(original)
                    cfg = datos.leer_configuracion(ini)['ACCESS']
                    self.assertEqual(cfg['ruta_mdb'], ruta)
                    self.assertEqual(cfg['ruta_mdb_auditoria'], 'Auditoría.mdb')
                    self.assertEqual(ini.read_bytes(), original)
