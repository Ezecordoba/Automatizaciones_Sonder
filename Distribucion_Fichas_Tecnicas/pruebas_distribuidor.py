# -*- coding: utf-8 -*-
import configparser
import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path

import fitz
from PIL import Image

import Distribuidor_Fichas as d


def crear_pdf(path, paginas):
    with fitz.open() as doc:
        for codigo, tachada in paginas:
            p = doc.new_page(width=842, height=595)
            if codigo:
                p.insert_text((420, 85), codigo, fontsize=18, color=(.94, .1, .1))
            p.insert_text((40, 200), "Ficha de prueba")
            if tachada:
                p.draw_line((1, 1), (841, 594), color=(1, 0, 0), width=1)
        doc.save(str(path))


class Pruebas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.inbox = self.root/"entrada"
        self.inbox.mkdir()
        self.ds = {f: [self.root/(f+str(i)) for i in (1,2)] for f in ("pdf","jpg")}
        for p in self.ds["pdf"]+self.ds["jpg"]:
            p.mkdir()
        self.ajustes = dict(lado=2048, calidad=95, espera=0)

    def tearDown(self):
        self.tmp.cleanup()

    def previous(self, name):
        for dest in self.ds["jpg"]:
            Image.new("RGB", (32,32), "blue").save(dest/name, "JPEG")

    def test_ignora_gitkeep_pero_avisa_otros_formatos(self):
        (self.inbox/".gitkeep").touch()
        (self.inbox/"archivo.txt").touch()
        with self.assertLogs(d.LOG, level="WARNING") as logs:
            d.examinar({self.inbox: ("BELEN", self.ds)}, self.inbox, "simular", self.ajustes)
        self.assertIn("archivo.txt", "\n".join(logs.output))
        self.assertNotIn(".gitkeep", "\n".join(logs.output))

    def test_indice_actualiza_nombres_y_detecta_conflicto_externo(self):
        from unittest.mock import patch
        dest = self.ds["jpg"][0]
        primero = dest/"123 A1 ZZ c=007 niños.jpg"
        otro = dest/"456 A1 ZZ.jpg"
        primero.touch()
        otro.touch()
        indice = d.IndiceJPG()
        codigo = "123 A1 ZZ C=007 N"
        # Conservar incluso el mismo mtime de carpeta: se comprueban nombres reales.
        with patch.object(d, "identidades_jpg", wraps=d.identidades_jpg) as parse:
            plan = d.planificar_jpgs([dest], [codigo], [], indice=indice)
            self.assertEqual(plan[0][1], primero)
            self.assertEqual(parse.call_count, 2)
            d.planificar_jpgs([dest], [codigo], [], indice=indice)
            self.assertEqual(parse.call_count, 2)
            previo = dest.stat()
            segundo = dest/"123 A1 ZZ C=007 NIÑOS.jpg"
            segundo.touch()
            os.utime(dest, ns=(previo.st_atime_ns, previo.st_mtime_ns))
            with self.assertRaisesRegex(ValueError, "CONFLICTO JPG"):
                d.planificar_jpgs([dest], [codigo], [], indice=indice)
            self.assertEqual(parse.call_count, 3)
            primero.unlink()
            plan = d.planificar_jpgs([dest], [codigo], [], indice=indice)
            self.assertEqual(plan[0][1], segundo)
            self.assertEqual(parse.call_count, 3)
            segundo.unlink()
            plan = d.planificar_jpgs([dest], [codigo], [], indice=indice)
            self.assertIsNone(plan[0][1])

    def test_indice_refresca_cambios_del_distribuidor_y_limite(self):
        indice = d.IndiceJPG(max_carpetas=1, max_nombres=5)
        ds = {"jpg": self.ds["jpg"], "pdf": []}
        jpg = self.inbox/"123 A1 ZZ c=007.jpg"
        Image.new("RGB", (20, 20), "green").save(jpg, "JPEG")
        d.procesar(jpg, "BELEN", ds, self.ajustes, True, indice=indice)
        codigo = "123 A1 ZZ 007"
        plan = d.planificar_jpgs(ds["jpg"], [codigo], [], usuario="BELEN", indice=indice)
        self.assertTrue(all(p[1].name == codigo+".jpg" for p in plan))
        self.assertLessEqual(len(indice.carpetas), 1)
        # El índice no conserva metadatos de tipo de archivo si el nombre sigue igual.
        dest = ds["jpg"][1]
        objetivo = dest/(codigo+".jpg")
        objetivo.unlink()
        objetivo.mkdir()
        with self.assertRaisesRegex(ValueError, "no es un archivo regular"):
            d.planificar_jpgs([dest], [codigo], [], usuario="BELEN", indice=indice)

    def test_huella_fuente_reutilizada_y_copias_verificadas(self):
        from unittest.mock import patch
        codigo = "123 A1 ZZ"
        imagen = self.inbox/(codigo+".jpg")
        Image.new("RGB", (30, 15), "red").save(imagen, "JPEG")
        plan = d.planificar_jpgs(self.ds["jpg"], [codigo], [])
        with patch.object(d, "huella", wraps=d.huella) as h:
            d.aplicar_plan_jpgs(plan, {codigo: imagen}, True)
            llamadas = [Path(c.args[0]) for c in h.call_args_list]
        self.assertEqual(llamadas.count(imagen), 1)
        for carpeta in self.ds["jpg"]:
            destino = carpeta/imagen.name
            self.assertIn(destino, llamadas)
            self.assertEqual(destino.read_bytes(), imagen.read_bytes())

    def test_vectorial_rotaciones_y_anotaciones(self):
        with fitz.open() as doc:
            for rotation in (0, 90, 180, 270):
                doc.new_page(width=800, height=600)
                page = doc[-1]
                page.draw_line((2, 2), (798, 598), color=(0, 0, 0))
                page.set_rotation(rotation)
            doc.new_page(width=800, height=600)
            doc[-1].draw_line((5, 5), (300, 250), color=(1, 0, 0))
            doc.new_page(width=800, height=600)
            doc[-1].add_line_annot((2, 598), (798, 2))
            self.assertEqual([d.diagonal_vectorial(page) for page in doc],
                             [True, True, True, True, False, True])

    def test_tiempos_en_log_de_lote(self):
        jpg = self.inbox/"123 A1 ZZ 007.jpg"
        Image.new("RGB", (30, 15), "red").save(jpg, "JPEG")
        ds = {"jpg": self.ds["jpg"], "pdf": []}
        with self.assertLogs(d.LOG, level="INFO") as logs:
            rc = d.examinar({self.inbox: ("BELEN", ds)}, self.inbox, "simular", self.ajustes)
        self.assertEqual(rc, 0)
        for etapa in ("COPIA TEMPORAL Y VERIFICAR DESTINOS", "BUSCAR COINCIDENCIAS JPG",
                      "DISTRIBUIR JPG", "ARCHIVO TOTAL", "LOTE TOTAL"):
            self.assertIn("TIEMPO | " + etapa, "\n".join(logs.output))
        self.assertTrue(jpg.exists())

    def test_normalizacion_codigos(self):
        pares = [
            ("123 ar zz", "123 AR ZZ"),
            ("123 AR ZZ 04", "123 AR ZZ 04"),
            ("123 AR ZZ niÑo c=ab12345", "123 AR ZZ C=AB12345 N"),
            ("123 AR ZZ c = a niÑa", "123 AR ZZ C=A N"),
            ("123 AR ZZ Niños", "123 AR ZZ N"),
            ("123 AR ZZ 04 NIÑOS C=X123", "123 AR ZZ 04 C=X123 N"),
            ("123 AR ZZ c-KD TE Niña", "123 AR ZZ C=KD N TALLER EXTERNO"),
            ("123 AR ZZ C - KD PARA TALLER EXTERNO", "123 AR ZZ C=KD TALLER EXTERNO"),
            ("123 AR ZZ TE", "123 AR ZZ TALLER EXTERNO"),
        ]
        for original, esperado in pares:
            self.assertEqual(d.normalizar_codigo(original), esperado)
        for invalido in ("123 AR ZZ C=", "123 AR ZZ NIÑAS", "123 AR ZZ NIÑO NIÑA",
                         "123 AR ZZ C=AB C=CD", "123 AR ZZ EXTRA", "123 AR ZZ C=A/B"):
            self.assertIsNone(d.normalizar_codigo(invalido))
        self.assertEqual(d.identidades_jpg("123 ar zz niños c=xyz eliminado"),
                         [("123 AR ZZ C=XYZ N", True)])
        self.assertEqual(d.identidades_jpg("123_AR_ZZ_C-XYZ_NIÑO-Eliminado"),
                         [("123 AR ZZ C=XYZ N", True)])
        self.assertEqual(d.identidades_jpg("123 AR ZZ NIÑOeliminado"),
                         [("123 AR ZZ N", True)])
        self.assertEqual(len(d.identidades_jpg("123 AR ZZ C=XYZeliminado")), 2)
        for color in ("KD", "C=KD", "c=KD", "C-KD", "c-KD"):
            for inf in ("Niño", "Niña", "Niños", "niño", "niña", "niños",
                        "NIÑO", "NIÑA", "NIÑOS", "N", "n"):
                for taller in ("TE", "te", "Taller Externo", "taller externo",
                               "TALLER EXTERNO", "PARA TALLER EXTERNO"):
                    self.assertEqual(d.normalizar_codigo("123 A1 ZZ "+color+" "+inf+" "+taller,
                                                        usuario="BELEN"),
                                     "123 A1 ZZ KD N TALLER EXTERNO")
        for color in ("C=KD", "c=KD", "C-KD", "c-KD"):
            self.assertEqual(d.normalizar_codigo("123 A1 ZZ "+color+" N TE"),
                             "123 A1 ZZ C=KD N TALLER EXTERNO")
        self.assertNotEqual(d.normalizar_codigo("123 A1 ZZ KD"),
                            d.normalizar_codigo("123 A1 ZZ C=KD"))
        self.assertIsNone(d.normalizar_codigo("123 A1 ZZ TE", usuario="BELEN"))

    def test_sofia_taller_debajo_del_codigo_y_nombre_historico(self):
        pdf = self.inbox/"Externos.pdf"
        viejo = "123 A1 ZZ c-KD Niño - Taller externo.JPG"
        Image.new("RGB", (20,20), "blue").save(self.ds["jpg"][0]/viejo, "JPEG")
        with fitz.open() as doc:
            for codigo, etiqueta, y, x in (
                ("123 A1 ZZ C=KD N", "PARA TALLER EXTERNO", 105, 560),
                ("456 A1 ZZ c-01", "TE", 105, 560),
                ("789 A1 ZZ", "TALLER EXTERNO", 250, 560),
                ("234 A1 ZZ", "Taller Externo", 105, 565),
                ("345 A1 ZZ", "Taller Externo", 105, 50),
            ):
                page = doc.new_page(width=842, height=595)
                page.insert_text((560, 80), codigo, fontsize=18, color=(1,0,0))
                page.insert_text((x, y), etiqueta, fontsize=12, color=(1,0,0))
            doc.save(str(pdf))
        d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        comunes = {"456 A1 ZZ C=01 TALLER EXTERNO.jpg", "789 A1 ZZ.jpg",
                   "234 A1 ZZ TALLER EXTERNO.jpg", "345 A1 ZZ.jpg"}
        self.assertEqual({p.name for p in self.ds["jpg"][0].iterdir()}, comunes | {viejo})
        nuevo = "123 A1 ZZ C=KD N TALLER EXTERNO.jpg"
        self.assertEqual({p.name for p in self.ds["jpg"][1].iterdir()}, comunes | {nuevo})
        self.assertEqual((self.ds["jpg"][0]/viejo).read_bytes(),
                         (self.ds["jpg"][1]/nuevo).read_bytes())

    def test_indice_separa_reglas_de_color_por_persona(self):
        destino = self.ds["jpg"][0]
        anterior = destino/"123 A1 ZZ c-KD.jpg"
        anterior.touch()
        indice = d.IndiceJPG()
        b = d.planificar_jpgs([destino], ["123 A1 ZZ KD"], [], usuario="BELEN", indice=indice)
        s = d.planificar_jpgs([destino], ["123 A1 ZZ C=KD"], [], usuario="SOFIA", indice=indice)
        self.assertEqual(b[0][1], anterior)
        self.assertEqual(s[0][1], anterior)
        (destino/"123 A1 ZZ KD.jpg").touch()
        s = d.planificar_jpgs([destino], ["123 A1 ZZ C=KD"], [], usuario="SOFIA", indice=indice)
        self.assertEqual(s[0][1], anterior)
        with self.assertRaisesRegex(ValueError,"CONFLICTO JPG"):
            d.planificar_jpgs([destino], ["123 A1 ZZ KD"], [], usuario="BELEN", indice=indice)

    def test_actualiza_jpg_antiguos_y_anula(self):
        pdf = self.inbox/"Variantes.pdf"
        casos = [
            ("123 AR ZZ niños c=xyz.jpg", "123 AR ZZ niños c=xyz.jpg"),
            ("456 R1 ZZ c=AB.jpg", "456 R1 ZZ c=AB.jpg"),
            ("789 R2 ZZ niño.jpg", "789 R2 ZZ N_eliminado.jpg"),
            ("321 R1 ZZ niña eliminado.JPG", "321 R1 ZZ N_eliminado.jpg"),
            ("654 R1 ZZ C=15.jpg", "654 R1 ZZ C=15_eliminado.jpg"),
        ]
        for viejo, _ in casos:
            self.previous(viejo)
        self.previous("123 AR ZZ.jpg")
        self.previous("123 AR ZZ C=XYZ NIÑA TALLER EXTERNO.jpg")
        self.previous("123 AR ZZ C=ABC NIÑOS.jpg")
        crear_pdf(pdf, [
            ("123 AR ZZ C=xyz Niños", False),
            ("456 R1 ZZ C=AB", False),
            ("456 R1 ZZ c=ab", True),
            ("789 R2 ZZ niño", True),
            ("321 R1 ZZ NIÑA", True),
            ("654 R1 ZZ C=15", True),
            ("654 R1 ZZ C=12345 NIÑOS", False),
        ])
        original = pdf.read_bytes()
        antes = {p: p.read_bytes() for carpeta in self.ds["jpg"] for p in carpeta.iterdir()}
        d.procesar(pdf, "SOFIA", self.ds, self.ajustes, False)
        self.assertTrue(pdf.is_file())
        self.assertEqual(antes, {p: p.read_bytes() for carpeta in self.ds["jpg"] for p in carpeta.iterdir()})
        self.assertTrue(all(not list(p.iterdir()) for p in self.ds["pdf"]))
        d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        self.assertFalse(pdf.exists())
        esperados = {nuevo for _, nuevo in casos} | {
            "123 AR ZZ.jpg", "123 AR ZZ C=XYZ NIÑA TALLER EXTERNO.jpg",
            "123 AR ZZ C=ABC NIÑOS.jpg", "654 R1 ZZ C=12345 N.jpg"}
        for carpeta in self.ds["jpg"]:
            self.assertEqual({p.name for p in carpeta.iterdir()}, esperados)
            for viejo, nuevo in casos:
                if nuevo.endswith("_eliminado.jpg"):
                    self.assertEqual((carpeta/nuevo).read_bytes(), antes[carpeta/viejo])
                else:
                    self.assertNotEqual((carpeta/nuevo).read_bytes(), antes[carpeta/viejo])
            for ajeno in ("123 AR ZZ.jpg", "123 AR ZZ C=XYZ NIÑA TALLER EXTERNO.jpg", "123 AR ZZ C=ABC NIÑOS.jpg"):
                self.assertEqual((carpeta/ajeno).read_bytes(), antes[carpeta/ajeno])
        pdf.write_bytes(original)
        d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        for carpeta in self.ds["jpg"]:
            self.assertEqual({p.name for p in carpeta.iterdir()}, esperados)
        for carpeta in self.ds["pdf"]:
            self.assertEqual((carpeta/pdf.name).read_bytes(), original)

    def test_conflicto_en_un_destino_no_modifica_ninguno(self):
        pdf = self.inbox/"Conflicto.pdf"
        self.previous("123 AR ZZ niños c=xyz.jpg")
        Image.new("RGB",(32,32),"green").save(self.ds["jpg"][1]/"123 AR ZZ C=XYZ NIÑA.jpg")
        crear_pdf(pdf, [("123 AR ZZ C=xyz Niños", False)])
        antes = {p: p.read_bytes() for carpeta in self.ds["jpg"] for p in carpeta.iterdir()}
        for aplicar in (False, True):
            with self.assertRaisesRegex(ValueError, "CONFLICTO JPG"):
                d.procesar(pdf, "SOFIA", self.ds, self.ajustes, aplicar)
            self.assertTrue(pdf.exists())
            self.assertEqual(antes, {p: p.read_bytes() for carpeta in self.ds["jpg"] for p in carpeta.iterdir()})
            self.assertTrue(all(not list(p.iterdir()) for p in self.ds["pdf"]))

    def test_reintento_si_falla_copia_con_nombre_historico(self):
        from unittest.mock import patch
        pdf = self.inbox/"Reintento.pdf"
        self.previous("123 AR ZZ niños c=xyz.jpg")
        crear_pdf(pdf, [("123 AR ZZ C=XYZ NIÑOS", False)])
        copia = d.copiar_seguro
        def fallar(src, dst, *args, **kwargs):
            if dst.parent == self.ds["jpg"][0]:
                raise OSError("Fallo de copia simulado")
            return copia(src, dst, *args, **kwargs)
        with patch.object(d, "copiar_seguro", side_effect=fallar):
            with self.assertRaises(OSError):
                d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        self.assertTrue(pdf.is_file())
        self.assertEqual({p.name for p in self.ds["jpg"][0].iterdir()},
                         {"123 AR ZZ niños c=xyz.jpg"})
        d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        self.assertFalse(pdf.exists())
        for carpeta in self.ds["jpg"]:
            self.assertEqual({p.name for p in carpeta.iterdir()}, {"123 AR ZZ niños c=xyz.jpg"})

    def test_anulado_no_se_reactiva_y_nombre_ambiguo(self):
        pdf = self.inbox/"Bloqueado.pdf"
        self.previous("123 AR ZZ C=XYZ eliminado.jpg")
        crear_pdf(pdf, [("123 AR ZZ C=xyz", False)])
        with self.assertRaisesRegex(ValueError, "PRODUCTO ANULADO"):
            d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        self.assertTrue(pdf.exists())
        pdf.unlink()
        for carpeta in self.ds["jpg"]:
            (carpeta/"123 AR ZZ C=XYZ eliminado.jpg").rename(carpeta/"123 AR ZZ C=XYZeliminado.jpg")
        crear_pdf(pdf, [("123 AR ZZ C=xyz", True)])
        with self.assertRaisesRegex(ValueError, "NOMBRE JPG AMBIGUO"):
            d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        self.assertTrue(pdf.exists())
        self.assertTrue(all(not list(p.iterdir()) for p in self.ds["pdf"]))

    def test_respaldo_imagen_si_falla_lectura_vectorial(self):
        from unittest.mock import patch
        pdf = self.inbox/"Respaldo.pdf"
        self.previous("123 A1 ZZ.jpg")
        crear_pdf(pdf, [("123 A1 ZZ", True), ("456 A1 ZZ", False)])
        with patch.object(fitz.Page, "get_cdrawings", side_effect=SystemError("Fallo vectorial simulado")):
            with self.assertLogs(d.LOG, level="INFO") as logs:
                d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        registro = "\n".join(logs.output)
        self.assertIn("DETECCION VECTORIAL FALLIDA", registro)
        self.assertIn("RESPALDO IMAGEN | página 1 | TACHADA", registro)
        self.assertIn("RESPALDO IMAGEN | página 2 | VALIDA", registro)
        self.assertFalse(pdf.exists())
        for carpeta in self.ds["jpg"]:
            self.assertEqual({p.name for p in carpeta.iterdir()},
                             {"123 A1 ZZ_eliminado.jpg", "456 A1 ZZ.jpg"})
        for carpeta in self.ds["pdf"]:
            self.assertTrue((carpeta/pdf.name).is_file())

    def test_si_fallan_ambas_detecciones_conserva_pdf_y_destinos(self):
        from unittest.mock import patch
        pdf = self.inbox/"Fallos.pdf"
        crear_pdf(pdf, [("123 A1 ZZ", False)])
        self.previous("123 A1 ZZ.jpg")
        antes = {p: p.read_bytes() for carpeta in self.ds["jpg"] for p in carpeta.iterdir()}
        with patch.object(fitz.Page, "get_cdrawings", side_effect=SystemError("Fallo vectorial simulado")):
            with patch.object(d, "diagonal_roja_raster", side_effect=RuntimeError("Fallo imagen simulado")):
                with self.assertRaisesRegex(RuntimeError, "No se pudo detectar el tachado mediante imagen"):
                    d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        self.assertTrue(pdf.is_file())
        self.assertEqual(antes, {p: p.read_bytes() for carpeta in self.ds["jpg"] for p in carpeta.iterdir()})
        self.assertTrue(all(not list(p.iterdir()) for p in self.ds["pdf"]))

    def test_pdf_casos_y_simulacion(self):
        pdf = self.inbox/"Fichas.pdf"
        self.previous("240 R1 JB.jpg")
        self.previous("344 R1 HV.jpg")
        self.previous("004 R1 JB.jpg")
        crear_pdf(pdf, [
            ("240 R1 JB", True),
            ("344 R1 HV", True), ("344 R1 HV", False),
            ("004 R1 JB", True), ("004 R2 JG", False),
            ("051 R1 FP 04", False),
            ("025 R1 JB", True), # no hay JPG previo
        ])
        old = d.huella(self.ds["jpg"][0]/"344 R1 HV.jpg")
        original = pdf.read_bytes()
        d.procesar(pdf, "SOFIA", self.ds, self.ajustes, False)
        self.assertTrue(pdf.exists())
        self.assertEqual(old, d.huella(self.ds["jpg"][0]/"344 R1 HV.jpg"))
        self.assertFalse((self.ds["jpg"][0]/"240 R1 JB_eliminado.jpg").exists())
        self.assertFalse((self.ds["pdf"][0]/pdf.name).exists())
        d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        self.assertFalse(pdf.exists())
        for dest in self.ds["pdf"]:
            self.assertEqual((dest/"Fichas.pdf").read_bytes(), original)
        for dest in self.ds["jpg"]:
            self.assertTrue((dest/"240 R1 JB_eliminado.jpg").exists())
            self.assertFalse((dest/"240 R1 JB.jpg").exists())
            self.assertTrue((dest/"004 R1 JB_eliminado.jpg").exists())
            self.assertFalse((dest/"004 R1 JB.jpg").exists())
            self.assertFalse((dest/"344 R1 HV_eliminado.jpg").exists())
            self.assertFalse((dest/"025 R1 JB_eliminado.jpg").exists())
            self.assertNotEqual(old, d.huella(dest/"344 R1 HV.jpg"))
            for name in ("344 R1 HV.jpg","004 R2 JG.jpg","051 R1 FP 04.jpg"):
                with Image.open(dest/name) as im:
                    self.assertEqual(max(im.size),2048)
                    self.assertEqual(im.format,"JPEG")
        # Reingreso del PDF: operaciones idempotentes.
        pdf.write_bytes(original)
        d.procesar(pdf,"SOFIA",self.ds,self.ajustes,True)
        self.assertFalse(pdf.exists())
        self.assertFalse((self.ds["jpg"][0]/"240 R1 JB_eliminado_eliminado.jpg").exists())

    def test_conflicto_y_codigo_desconocido(self):
        for paginas in [[("240 R1 JB",False),("240 R1 JB",False)],[(None,False)]]:
            pdf=self.inbox/"conflicto.pdf"
            crear_pdf(pdf,paginas)
            with self.assertRaises(ValueError):
                d.procesar(pdf,"SOFIA",self.ds,self.ajustes,True)
            self.assertTrue(pdf.exists())
            for p in self.ds["jpg"]+self.ds["pdf"]:
                self.assertEqual(list(p.iterdir()), [])
            pdf.unlink()

    def test_belen_normaliza_y_conserva_bytes(self):
        jpg = self.inbox/"123 A1 ZZ Niños c=007 TE.JPEG"
        Image.new("RGB", (47, 19), "red").save(jpg, "JPEG", quality=72)
        original = jpg.read_bytes()
        ds = {"jpg": self.ds["jpg"], "pdf": []}
        antiguo = "123 a1 zz c-007 niña - Taller externo.JPG"
        Image.new("RGB",(32,32),"blue").save(ds["jpg"][0]/antiguo, "JPEG")
        # En el segundo destino nunca hubo esa ficha: crear nombre nuevo limpio.
        ajenos = ("123 A1 ZZ C=008 NIÑOS TE.jpg", "123 A1 ZZ C=007 NIÑA.jpg", "123 A1 ZZ 007.jpg")
        for nombre in ajenos:
            self.previous(nombre)
        antes = {p: p.read_bytes() for carpeta in ds["jpg"] for p in carpeta.iterdir()}
        d.procesar(jpg, "BELEN", ds, self.ajustes, False)
        self.assertTrue(jpg.exists())
        self.assertEqual(antes, {p: p.read_bytes() for carpeta in ds["jpg"] for p in carpeta.iterdir()})
        d.procesar(jpg, "BELEN", ds, self.ajustes, True)
        self.assertFalse(jpg.exists())
        for carpeta, nombre in zip(ds["jpg"], (antiguo, "123 A1 ZZ 007 N TALLER EXTERNO.jpg")):
            self.assertEqual({p.name for p in carpeta.iterdir()}, {nombre} | set(ajenos))
            self.assertEqual((carpeta/nombre).read_bytes(), original)
            for ajeno in ajenos:
                self.assertEqual((carpeta/ajeno).read_bytes(), antes[carpeta/ajeno])

    def test_belen_anula_con_imagen_recibida_y_reintenta(self):
        jpg = self.inbox/"123 A1 ZZ niña c=KD eliminado.JPG"
        Image.new("RGB", (40, 20), "red").save(jpg, "JPEG")
        original = jpg.read_bytes()
        self.previous("123 a1 zz c=KD niña.jpg")
        ds = {"jpg": self.ds["jpg"], "pdf": []}
        # Un destino vigente y otro ya anulado con nombre histórico.
        carpeta = ds["jpg"][1]
        (carpeta/"123 a1 zz c=KD niña.jpg").rename(carpeta/"123 A1 ZZ NIÑA c=KD eliminado.JPG")
        d.procesar(jpg, "BELEN", ds, self.ajustes, True)
        nombre = "123 A1 ZZ KD N_eliminado.jpg"
        for carpeta in ds["jpg"]:
            self.assertEqual({p.name for p in carpeta.iterdir()}, {nombre})
            self.assertEqual((carpeta/nombre).read_bytes(), original)
        jpg.write_bytes(original)
        d.procesar(jpg, "BELEN", ds, self.ajustes, True)
        self.assertFalse(jpg.exists())
        # Un JPG ya marcado como eliminado puede distribuirse sin copia previa.
        nuevo = self.inbox/"456 A1 ZZ 004 NIÑO eliminado.jpg"
        nuevo.write_bytes(original)
        d.procesar(nuevo, "BELEN", ds, self.ajustes, True)
        for carpeta in ds["jpg"]:
            self.assertEqual((carpeta/"456 A1 ZZ 004 N_eliminado.jpg").read_bytes(), original)

    def test_belen_conflicto_en_segundo_destino_no_modifica_primero(self):
        jpg = self.inbox/"123 A1 ZZ c=007 NIÑOS.jpg"
        Image.new("RGB", (40, 20), "red").save(jpg, "JPEG")
        self.previous("123 a1 zz niños c=007.jpg")
        Image.new("RGB", (32, 32), "green").save(self.ds["jpg"][1]/"123 A1 ZZ C=007 NIÑOS_eliminado.jpg")
        ds = {"jpg": self.ds["jpg"], "pdf": []}
        antes = {p: p.read_bytes() for carpeta in ds["jpg"] for p in carpeta.iterdir()}
        for aplicar in (False, True):
            with self.assertRaisesRegex(ValueError, "CONFLICTO JPG"):
                d.procesar(jpg, "BELEN", ds, self.ajustes, aplicar)
            self.assertTrue(jpg.exists())
            self.assertEqual(antes, {p: p.read_bytes() for carpeta in ds["jpg"] for p in carpeta.iterdir()})

    def test_belen_nombre_no_reconocido_ambiguo_y_no_reactivacion(self):
        ds = {"jpg": self.ds["jpg"], "pdf": []}
        for nombre, motivo in (("producto.jpg", "CODIGO JPG DE ENTRADA NO RECONOCIDO"),
                                ("123 A1 ZZ TE.jpg", "CODIGO JPG DE ENTRADA NO RECONOCIDO"),
                                ("123 A1 ZZ C=KDeliminado.jpg", "NOMBRE JPG DE ENTRADA AMBIGUO")):
            jpg = self.inbox/nombre
            Image.new("RGB", (40, 20), "red").save(jpg, "JPEG")
            with self.assertRaisesRegex(ValueError, motivo):
                d.procesar(jpg, "BELEN", ds, self.ajustes, True)
            self.assertTrue(jpg.is_file())
            self.assertTrue(all(not list(p.iterdir()) for p in ds["jpg"]))
        self.previous("123 A1 ZZ 007 NIÑO eliminado.jpg")
        jpg = self.inbox/"123 A1 ZZ 007 NIÑO.jpg"
        Image.new("RGB", (40, 20), "red").save(jpg, "JPEG")
        with self.assertRaisesRegex(ValueError, "PRODUCTO ANULADO CON JPG VIGENTE"):
            d.procesar(jpg, "BELEN", ds, self.ajustes, True)
        self.assertTrue(jpg.exists())
        for carpeta in ds["jpg"]:
            self.assertEqual({p.name for p in carpeta.iterdir()}, {"123 A1 ZZ 007 NIÑO eliminado.jpg"})

    def test_belen_destino_faltante_reintento_y_actualizacion(self):
        jpg=self.inbox/"051 R1 FP 04.jpg"
        Image.new("RGB",(40,20),"red").save(jpg,"JPEG")
        original=jpg.read_bytes()
        self.previous(jpg.name)
        ds={"jpg":self.ds["jpg"],"pdf":[]}
        (ds["jpg"][1]/jpg.name).unlink()
        ds["jpg"][1].rmdir()
        with self.assertRaises(OSError):
            d.procesar(jpg,"BELEN",ds,self.ajustes,True)
        self.assertTrue(jpg.exists())
        ds["jpg"][1].mkdir()
        d.procesar(jpg,"BELEN",ds,self.ajustes,True)
        self.assertFalse(jpg.exists())
        for dest in ds["jpg"]:
            self.assertEqual((dest/jpg.name).read_bytes(),original)

    def test_fallo_en_mitad_reintento(self):
        from unittest.mock import patch
        jpg=self.inbox/"123 A1 ZZ 004.jpg"
        Image.new("RGB",(40,20),"green").save(jpg,"JPEG")
        ds={"jpg":self.ds["jpg"],"pdf":[]}
        original=d.copiar_seguro
        def fallar(src,dst,*args,**kwargs):
            if dst.parent==ds["jpg"][1]:
                raise OSError("Fallo simulado")
            return original(src,dst,*args,**kwargs)
        with patch.object(d,"copiar_seguro",side_effect=fallar):
            with self.assertRaises(OSError):
                d.procesar(jpg,"BELEN",ds,self.ajustes,True)
        self.assertTrue(jpg.exists())
        self.assertTrue((ds["jpg"][0]/jpg.name).exists())
        d.procesar(jpg,"BELEN",ds,self.ajustes,True)
        self.assertFalse(jpg.exists())

    def test_estructura_y_ini(self):
        c=configparser.ConfigParser(interpolation=None)
        plantilla=Path(__file__).with_name(d.NOMBRE_INI)
        if not plantilla.is_file():
            plantilla=Path(__file__).with_name("configuracion_distribucion_fichas.ejemplo.ini")
        c.read(plantilla,encoding="utf-8-sig")
        c["GENERAL"]["carpeta_transito"]=str(self.inbox)
        # Sustituye únicamente las rutas UNC para probar en un directorio local.
        for s in c.sections()[1:]:
            for k in c[s]:
                c[s][k]=str(self.root/(s.split("\\")[0]+"_"+k)/"{anio}") if "{anio}" in s else str(self.root/(s.split("\\")[0]+"_"+k))
        p=self.root/"prueba.ini"
        with p.open("w",encoding="utf-8") as f:
            c.write(f)
        raiz,ajustes,reglas=d.cargar_config(p)
        rutas=d.expandir_rutas(raiz,reglas,2026,crear=True)
        self.assertEqual(len(rutas),50)
        self.assertEqual(sum(len(v[1]["pdf"])+len(v[1]["jpg"]) for v in rutas.values()),150)
        self.assertTrue(all(r.is_dir() for r in rutas))
        old=raiz/"BELEN"/"2025"/"OTOÑO_INVIERNO"/"NATACION"
        old.mkdir(parents=True)
        total=d.expandir_rutas(raiz,reglas,2026,crear=True)
        self.assertIn(old,total)
        self.assertEqual(len(total),51)

    def test_pdf_real_opcional(self):
        path=os.environ.get("PDF_PRUEBA")
        if not path:
            self.skipTest("Definir PDF_PRUEBA para repetir la prueba con el PDF real")
        jpgs, anulaciones=d.analizar_pdf(Path(path),self.root,self.ajustes)
        self.assertEqual(len(jpgs),14)
        self.assertEqual(anulaciones,[])
        self.assertIn("240 R1 JB",jpgs)


if __name__=="__main__":
    unittest.main(verbosity=2)
