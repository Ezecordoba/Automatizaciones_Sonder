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
                p.insert_text((590, 85), codigo, fontsize=24, color=(.94, .1, .1))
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

    def test_codigos_con_sufijos(self):
        # Datos sintéticos; no incluir fichas ni identificadores de producción.
        pdf = self.inbox/"Variantes.pdf"
        crear_pdf(pdf, [
            ("123 AR ZZ c=XY", False),
            ("456 R2 ZZ Niños", False),
            ("789 R1 ZZ 04", False),
            ("123 AR ZZ c=123", True),
        ])
        with fitz.open(str(pdf)) as doc:
            self.assertEqual([d.codigo_pagina(p, fitz) for p in doc],
                             ["123 AR ZZ c=XY", "456 R2 ZZ Niños", "789 R1 ZZ 04", "123 AR ZZ c=123"])
        self.previous("123 AR ZZ c=123.jpg")
        d.procesar(pdf, "SOFIA", self.ds, self.ajustes, True)
        for dest in self.ds["jpg"]:
            for nombre in ("123 AR ZZ c=XY", "456 R2 ZZ Niños", "789 R1 ZZ 04"):
                self.assertTrue((dest/(nombre+".jpg")).is_file())
            self.assertTrue((dest/"123 AR ZZ c=123_eliminado.jpg").is_file())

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
        jpg=self.inbox/"producto.jpg"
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
