# -*- coding: utf-8 -*-
"""Distribución de fichas técnicas y fichas de ruta. Python 3.8+."""
import argparse
import configparser
import datetime as dt
import hashlib
import logging
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
from collections import defaultdict, OrderedDict
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

CODIGO_BASE = re.compile(r"[0-9]{3} [A-Z0-9]{2} [A-Z0-9]{2}(?= |$)")
COLOR_EXPLICITO = re.compile(r"C=([A-Z0-9]+)")
INFANTIL = {"NIÑO", "NIÑA", "NIÑOS", "N"}
TALLER_EXTERNO = {"TE", "TALLER EXTERNO", "PARA TALLER EXTERNO", "PARA TE"}
NOMBRE_INI = "configuracion_distribucion_fichas.ini"
LOG = logging.getLogger("distribuidor")


class Pendiente(Exception):
    """El archivo aún no está listo."""


def carpeta_programa():
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    if getattr(sys, "frozen", False) and not (base / NOMBRE_INI).is_file() and (base.parent / NOMBRE_INI).is_file():
        return base.parent
    return base


def cargar_config(archivo):
    cfg = configparser.ConfigParser(interpolation=None)
    with Path(archivo).open("r", encoding="utf-8-sig") as f:
        cfg.read_file(f)
    g = cfg["GENERAL"]
    raiz = Path(g["carpeta_transito"])
    if not raiz.is_absolute():
        raiz = Path(archivo).resolve().parent / raiz
    raiz = raiz.resolve()
    ajustes = {
        "lado": g.getint("jpg_lado_mayor", fallback=2048),
        "calidad": g.getint("jpg_calidad", fallback=95),
        "espera": g.getint("segundos_estabilidad", fallback=30),
    }
    if not 256 <= ajustes["lado"] <= 8192 or not 1 <= ajustes["calidad"] <= 100 or ajustes["espera"] < 0:
        raise ValueError("Configuración de JPG o estabilidad fuera de rango")
    reglas = {}
    for sec in cfg.sections():
        if sec == "GENERAL":
            continue
        partes = PureWindowsPath(sec).parts
        if len(partes) not in (2, 4) or partes[0] not in ("BELEN", "SOFIA"):
            raise ValueError("Sección de origen inválida: " + sec)
        if any(p in (".", "..") for p in partes):
            raise ValueError("Origen no permitido: " + sec)
        if len(partes) == 2 and partes[1] != "BASICOS":
            raise ValueError("Origen sin año inválido: " + sec)
        if len(partes) == 4 and (partes[1] != "{anio}" or partes[2] not in ("OTOÑO_INVIERNO", "PRIMAVERA_VERANO")):
            raise ValueError("Origen anual inválido: " + sec)
        destinos = {"jpg": [], "pdf": []}
        for k, v in cfg[sec].items():
            m = re.fullmatch(r"destino_(jpg|pdf)_([1-9][0-9]*)", k)
            if not m or not v.strip():
                raise ValueError("Destino inválido: " + sec + " / " + k)
            if not Path(v).is_absolute():
                raise ValueError("La ruta de destino debe ser absoluta: " + v)
            if "{" in v.replace("{anio}", "") or "}" in v.replace("{anio}", ""):
                raise ValueError("Variable de destino desconocida: " + v)
            if len(partes) == 2 and "{anio}" in v:
                raise ValueError("BASICOS no debe depender del año: " + sec)
            destinos[m.group(1)].append((int(m.group(2)), v))
        for fmt in destinos:
            ordenados = sorted(destinos[fmt])
            if len({i for i, _ in ordenados}) != len(ordenados):
                raise ValueError("Numeración de destinos repetida: " + sec)
            destinos[fmt] = [v for _, v in ordenados]
            if len(set(os.path.normcase(v) for v in destinos[fmt])) != len(destinos[fmt]):
                raise ValueError("Destino repetido: " + sec)
        if not destinos["jpg"] or (partes[0] == "SOFIA" and not destinos["pdf"]) or (partes[0] == "BELEN" and destinos["pdf"]):
            raise ValueError("Faltan destinos o hay un formato no permitido: " + sec)
        reglas[partes] = destinos
    if not reglas:
        raise ValueError("No hay rutas configuradas")
    return raiz, ajustes, reglas


def dentro(path, raiz):
    try:
        path.resolve().relative_to(raiz.resolve())
        return True
    except ValueError:
        return False


def dentro_lexico(path, raiz):
    # Comparación sin consultar la red. La ausencia de un destino se informa
    # al verificar ese destino, sin impedir el armado de las reglas.
    a = os.path.normcase(os.path.abspath(str(path)))
    b = os.path.normcase(os.path.abspath(str(raiz)))
    try:
        return os.path.commonpath([a, b]) == b
    except ValueError:
        return False


def expandir_rutas(raiz, reglas, year, crear=False):
    """Garantiza el año actual y siguiente; procesa también años previos existentes."""
    rutas = {}
    for partes, destinos in reglas.items():
        usuario = partes[0]
        if len(partes) == 2:
            candidatas = [(None, True)]
        else:
            years = {year, year + 1}
            base = raiz / usuario
            if base.is_dir():
                for sub in base.iterdir():
                    if sub.is_dir() and re.fullmatch(r"[0-9]{4}", sub.name):
                        years.add(int(sub.name))
            candidatas = [(y, y in (year, year + 1)) for y in sorted(years)]
        for y, requerida in candidatas:
            ruta = raiz.joinpath(*(p.replace("{anio}", str(y)) for p in partes))
            if not dentro(ruta, raiz):
                raise ValueError("Ruta de tránsito fuera de su raíz: " + str(ruta))
            if crear and requerida:
                ruta.mkdir(parents=True, exist_ok=True)
            if ruta.exists() and not ruta.is_dir():
                raise ValueError("La ruta de tránsito no es una carpeta: " + str(ruta))
            if requerida or ruta.is_dir():
                ds = {fmt: [Path(v.replace("{anio}", str(y))) for v in vals]
                      for fmt, vals in destinos.items()}
                for dst in ds["jpg"] + ds["pdf"]:
                    if dentro_lexico(dst, raiz) or dentro_lexico(raiz, dst):
                        raise ValueError("Destino y tránsito se superponen: " + str(dst))
                if ruta in rutas:
                    raise ValueError("Origen duplicado: " + str(ruta))
                rutas[ruta] = (usuario, ds)
    return rutas


def huella(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def firma(path):
    st = path.stat()
    return (st.st_size, st.st_mtime_ns, st.st_ino)


def snapshot(src, work, espera):
    before = firma(src)
    if not before[0] or time.time() - before[1] / 1e9 < espera:
        raise Pendiente("archivo vacío o recién modificado")
    copia = work / ("entrada" + src.suffix.lower())
    shutil.copyfile(str(src), str(copia))
    digest = huella(copia)
    if firma(src) != before or huella(src) != digest or firma(src) != before:
        raise Pendiente("el archivo cambió mientras se copiaba")
    return copia, before, digest


def verificar_origen(src, before, digest):
    if firma(src) != before or huella(src) != digest or firma(src) != before:
        raise Pendiente("el archivo de origen cambió durante el procesamiento")


def verificar_destinos(ds):
    for d in set(ds["jpg"] + ds["pdf"]):
        # No crear destinos automáticamente: un error de escritura de ruta podría
        # terminar distribuyendo archivos a una ubicación equivocada.
        if not d.is_dir():
            raise OSError("Destino inexistente o inaccesible: " + str(d))


def copiar_seguro(src, dst, aplicar, digest=None):
    digest = digest or huella(src)
    if dst.exists():
        if not dst.is_file():
            raise OSError("El destino no es un archivo: " + str(dst))
        if huella(dst) == digest:
            LOG.info("SIN CAMBIOS | %s", dst)
            return
        accion = "ACTUALIZAR"
    else:
        accion = "COPIAR"
    LOG.info("%s%s | %s", "" if aplicar else "SIMULAR ", accion, dst)
    if not aplicar:
        return
    fd, tmpname = tempfile.mkstemp(prefix=".distribucion_", suffix=".tmp", dir=str(dst.parent))
    tmp = Path(tmpname)
    try:
        with os.fdopen(fd, "wb") as stream, Path(src).open("rb") as original:
            shutil.copyfileobj(original, stream, length=1024 * 1024)
            stream.flush()
            os.fsync(stream.fileno())
        if huella(tmp) != digest:
            raise OSError("Error al verificar la copia temporal: " + str(dst))
        os.replace(str(tmp), str(dst))
        if huella(dst) != digest:
            raise OSError("Error al verificar la copia final: " + str(dst))
    finally:
        if tmp.exists():
            tmp.unlink()


def normalizar_codigo(texto, historico=False, usuario="SOFIA"):
    """Identidad y nombre estándar según la persona; no renombra JPG vigentes."""
    texto = unicodedata.normalize("NFC", texto).upper()
    # Unificar C= y C- ANTES de interpretar los guiones de nombres históricos.
    texto = re.sub(r"(?<![A-Z0-9])C\s*[=-]\s*([A-Z0-9]+)", r"C=\1", texto)
    if historico:
        texto = re.sub(r"[_-]+", " ", texto)
    texto = " ".join(texto.split())
    base = CODIGO_BASE.match(texto)
    if not base:
        return None
    partes = texto[base.end():].split()
    cuarto = color = None
    infantil = taller = False
    i = 0
    while i < len(partes):
        token = partes[i]
        marca = COLOR_EXPLICITO.fullmatch(token)
        if marca:
            if color is not None:
                return None
            color = marca.group(1)
        elif token in INFANTIL:
            if infantil:
                return None
            infantil = True
        elif token == "TE" or partes[i:i+2] == ["TALLER", "EXTERNO"] or partes[i:i+3] == ["PARA", "TALLER", "EXTERNO"] or partes[i:i+2] == ["PARA", "TE"]:
            if taller:
                return None
            taller = True
            if token == "TALLER" or partes[i:i+2] == ["PARA", "TE"]:
                i += 1
            elif token == "PARA":
                i += 2
        elif usuario == "BELEN" and color is None and re.fullmatch(r"[A-Z0-9]+", token):
            # Para Belén el bloque adicional es el color, con o sin prefijo.
            color = token
        elif usuario == "SOFIA" and i == 0 and re.fullmatch(r"[A-Z0-9]{2}", token):
            # Compatibilidad con las fichas anteriores de cuatro bloques:
            # un cuarto bloque sin prefijo no se equipara con C=.
            cuarto = token
        else:
            return None
        i += 1
    if usuario == "BELEN" and (color is None or color in {"N", "TE"}):
        # Sin color, o color limpio indistinguible de una marca reservada.
        return None
    nombre = base.group()
    if cuarto:
        nombre += " " + cuarto
    if color:
        nombre += (" " if usuario == "BELEN" else " C=") + color
    if infantil:
        nombre += " N"
    if taller:
        nombre += " TALLER EXTERNO"
    return nombre


def identidades_jpg(nombre, usuario="SOFIA"):
    """Posibles (código, anulado) de un JPG según su regla de color."""
    texto = unicodedata.normalize("NFC", nombre).upper().strip()
    separado = re.search(r"[ _-]+ELIMINADO$", texto)
    if separado:
        codigo = normalizar_codigo(texto[:separado.start()], historico=True, usuario=usuario)
        return [(codigo, True)] if codigo else []
    resultados = []
    codigo = normalizar_codigo(texto, historico=True, usuario=usuario)
    if codigo:
        resultados.append((codigo, False))
    # Sin separador es ambiguo si ELIMINADO puede ser parte del color.
    if texto.endswith("ELIMINADO"):
        codigo = normalizar_codigo(texto[:-len("ELIMINADO")], historico=True, usuario=usuario)
        if codigo:
            resultados.append((codigo, True))
    return resultados


def identificar_jpg_entrada(src):
    """Belén indica el código y la anulación en el nombre del archivo."""
    identidades = identidades_jpg(src.stem, usuario="BELEN")
    if len(identidades) != 1:
        motivo = "NOMBRE JPG DE ENTRADA AMBIGUO" if identidades else "CODIGO JPG DE ENTRADA NO RECONOCIDO"
        raise ValueError(motivo + " | " + str(src))
    return identidades[0]


class IndiceJPG:
    """Índice temporal por ejecución; refresca nombres reales antes de cada uso."""
    def __init__(self, max_carpetas=8, max_nombres=100000):
        self.carpetas = OrderedDict()
        self.max_carpetas = max_carpetas
        self.max_nombres = max_nombres

    def buscar(self, carpeta, codigos, usuario="SOFIA"):
        # Los mismos nombres pueden tener identidades distintas para cada persona.
        clave = (os.path.normcase(os.path.abspath(str(carpeta))), usuario)
        # Enumerar nombres con scandir es barato y evita depender de la fecha
        # de modificación del directorio (puede ser imprecisa por red/SMB).
        # Solo se vuelve a interpretar un nombre si es nuevo o ha cambiado.
        with os.scandir(str(carpeta)) as entradas:
            actuales = {e.name for e in entradas if e.name.casefold().endswith((".jpg", ".jpeg"))}
        por_nombre, por_codigo = self.carpetas.pop(clave, ({}, defaultdict(set)))
        for nombre in por_nombre.keys() - actuales:
            for codigo, anulado in por_nombre.pop(nombre):
                entradas_codigo = por_codigo[codigo]
                entradas_codigo.discard((nombre, anulado))
                if not entradas_codigo:
                    del por_codigo[codigo]
        for nombre in actuales - por_nombre.keys():
            identidades = identidades_jpg(Path(nombre).stem, usuario=usuario)
            por_nombre[nombre] = identidades
            for codigo, anulado in identidades:
                por_codigo[codigo].add((nombre, anulado))
        # Acotar memoria en Python de 32 bits. Un directorio excepcionalmente
        # grande se puede consultar sin dejarlo retenido en la caché.
        if len(por_nombre) <= self.max_nombres:
            self.carpetas[clave] = (por_nombre, por_codigo)
            while (len(self.carpetas) > self.max_carpetas or
                   sum(len(nombres) for nombres, _ in self.carpetas.values()) > self.max_nombres):
                self.carpetas.popitem(last=False)

        encontrados = defaultdict(list)
        for codigo in sorted(codigos):
            for nombre, anulado in sorted(por_codigo.get(codigo, ())):
                archivo = carpeta / nombre
                if len(por_nombre[nombre]) != 1:
                    raise ValueError("NOMBRE JPG AMBIGUO | " + str(archivo))
                # No confiar en metadatos de archivo almacenados en memoria.
                if archivo.is_symlink() or not archivo.is_file():
                    raise ValueError("JPG de destino no es un archivo regular | " + str(archivo))
                encontrados[codigo].append((archivo, anulado))
        return encontrados


def planificar_jpgs(destinos, vigentes, anulaciones, usuario="SOFIA", indice=None):
    """Revisar TODOS los destinos antes de copiar el PDF o modificar un JPG."""
    codigos = set(vigentes) | set(anulaciones)
    plan = []
    if indice is None:
        indice = IndiceJPG()
    for carpeta in destinos:
        encontrados = indice.buscar(carpeta, codigos, usuario=usuario)
        for codigo in sorted(codigos):
            coincidencias = encontrados[codigo]
            if len(coincidencias) > 1:
                raise ValueError("CONFLICTO JPG | {} | {}".format(
                    codigo, " | ".join(str(a) for a, _ in coincidencias)))
            previo, anulado = coincidencias[0] if coincidencias else (None, False)
            vigente = codigo in vigentes
            if vigente and anulado:
                # No hay reactivación de prendas anuladas en este proceso.
                mensaje = "PRODUCTO ANULADO CON JPG VIGENTE" if usuario == "BELEN" else "PRODUCTO ANULADO CON PAGINA VIGENTE"
                raise ValueError(mensaje + " | " + str(previo))
            estandar = carpeta / (codigo + (".jpg" if vigente else "_eliminado.jpg"))
            # Los procesos existentes dependen del nombre histórico vigente.
            objetivo = previo if vigente and previo is not None else estandar
            if vigente and previo is not None and previo.name != estandar.name:
                LOG.info("NOMBRE HISTORICO CONSERVADO | %s", previo)
            # Si el nombre objetivo existe con otra identidad o tipo, no sobrescribir.
            if objetivo.exists() and (previo is None or not objetivo.samefile(previo)):
                raise ValueError("DESTINO JPG OCUPADO | " + str(objetivo))
            plan.append((codigo, previo, objetivo, vigente))
    return plan


def renombrar_jpg(previo, objetivo, aplicar):
    """Renombrar sin perder la imagen previa, incluso si solo cambia la caja."""
    if previo.name == objetivo.name:
        return
    LOG.info("%sRENOMBRAR | %s -> %s", "" if aplicar else "SIMULAR ", previo, objetivo)
    if not aplicar:
        return
    digest = huella(previo)
    if not objetivo.exists():
        os.rename(str(previo), str(objetivo))
    else:
        # Windows puede resolver ambos nombres al mismo archivo aunque cambie
        # únicamente la caja. Usar un nombre intermedio para fijar la escritura.
        if not objetivo.samefile(previo):
            raise OSError("El destino apareció durante el renombrado: " + str(objetivo))
        fd, nombre = tempfile.mkstemp(prefix=".normalizar_", suffix=".tmp", dir=str(previo.parent))
        os.close(fd)
        tmp = Path(nombre)
        try:
            os.replace(str(previo), str(tmp))
        except Exception:
            tmp.unlink()
            raise
        try:
            if objetivo.exists():
                raise OSError("Destino ocupado durante el renombrado: " + str(objetivo))
            os.rename(str(tmp), str(objetivo))
        except Exception:
            if not previo.exists():
                os.rename(str(tmp), str(previo))
            # Si no se puede restaurar, NO borrar el temporal que contiene la ficha.
            raise
    if huella(objetivo) != digest or objetivo.name not in {p.name for p in objetivo.parent.iterdir()}:
        raise OSError("No se pudo verificar el renombrado: " + str(objetivo))


def aplicar_plan_jpgs(plan, imagenes, aplicar, huellas=None):
    """Sofía aporta imágenes vigentes; Belén aporta el JPG recibido, también si está anulado."""
    huellas = dict(huellas or {})
    for codigo, previo, objetivo, vigente in plan:
        if codigo in imagenes:
            if previo is not None:
                renombrar_jpg(previo, objetivo, aplicar)
            if codigo not in huellas:
                huellas[codigo] = huella(imagenes[codigo])
            copiar_seguro(imagenes[codigo], objetivo, aplicar, huellas[codigo])
        elif vigente:
            raise ValueError("Falta JPG para código vigente: " + codigo)
        elif previo is None:
            LOG.warning("ANULACION SIN JPG PREVIO | %s", objetivo)
        elif previo.name == objetivo.name:
            LOG.info("YA ANULADO | %s", objetivo)
        else:
            renombrar_jpg(previo, objetivo, aplicar)


def dependencias():
    import fitz
    from PIL import Image, ImageCms
    return fitz, Image, ImageCms


def codigo_pagina(page, fitz):
    w, h = page.rect.width, page.rect.height
    matriz = page.rotation_matrix
    candidatos = []
    etiquetas = []
    for block in page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT).get("blocks", []):
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if not spans:
                continue
            bbox = fitz.Rect(line["bbox"]) * matriz
            if bbox.x0 < w * .48 or bbox.y0 > h * .30:
                continue
            textos = ("".join(s["text"] for s in spans), " ".join(s["text"] for s in spans))
            if any(" ".join(t.upper().split()) in TALLER_EXTERNO for t in textos):
                etiquetas.append(bbox)
            if bbox.y0 > h * .24:
                continue
            codigo = normalizar_codigo(textos[0])
            if codigo is None:
                codigo = normalizar_codigo(textos[1])
            if codigo is None:
                continue
            if not any(s["size"] >= h * .018 for s in spans):
                continue
            red = False
            for span in spans:
                c = span.get("color", 0)
                r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255
                if r >= 120 and r - g >= 50 and r - b >= 50:
                    red = True
            if red:
                candidatos.append((codigo, bbox))
    # Solo una etiqueta próxima y por debajo del encabezado pertenece a la
    # ficha, no una mención cualquiera de taller en el cuerpo del documento.
    candidates = set()
    for codigo, bbox in candidatos:
        for etiqueta in etiquetas:
            debajo = etiqueta.y0 >= bbox.y0 + bbox.height * .40 and -h*.012 <= etiqueta.y0-bbox.y1 <= h*.06
            alineada = min(bbox.x1, etiqueta.x1) > max(bbox.x0, etiqueta.x0) or abs(etiqueta.x0-bbox.x0) <= w*.04
            if debajo and alineada:
                if not codigo.endswith(" TALLER EXTERNO"):
                    codigo += " TALLER EXTERNO"
                break
        candidates.add(codigo)
    if len(candidates) != 1:
        raise ValueError("Código principal no identificado de forma única (página {}): {}".format(
            page.number + 1, ", ".join(sorted(candidates)) or "sin candidato"))
    return next(iter(candidates))


def diagonal_vectorial(page):
    w, h = page.rect.width, page.rect.height
    import fitz
    matriz = page.rotation_matrix
    aa, bb, cc, dd, ee, ff = tuple(matriz)

    def esquina(punto):
        x, y = punto.x / w, punto.y / h
        return (0 if x <= .10 else 1 if x >= .90 else None,
                0 if y <= .10 else 1 if y >= .90 else None)

    def cruza(a, b):
        ax, ay = a
        bx, by = b
        x, y = ax*aa + ay*cc + ee, ax*bb + ay*dd + ff
        u, v = bx*aa + by*cc + ee, bx*bb + by*dd + ff
        # Descartar trazos claramente cortos sin crear objetos Point.
        # Para los candidatos, conservar las transformaciones y umbrales
        # exactos del detector anterior, incluso cerca de los bordes.
        if abs(x-u) < .7*w or abs(y-v) < .7*h:
            return False
        a = fitz.Point(a) * matriz
        b = fitz.Point(b) * matriz
        ca, cb = esquina(a), esquina(b)
        return (None not in ca and None not in cb and ca[0] != cb[0] and ca[1] != cb[1]
                and abs(a.x-b.x) >= .8*w and abs(a.y-b.y) >= .8*h)

    # get_cdrawings evita construir objetos Point/Rect para miles de trazos.
    # Si la lectura vectorial falla, detectar_tachado mantiene el respaldo raster.
    leer = getattr(page, "get_cdrawings", None)
    if leer is None:
        leer = page.get_drawings
    for dibujo in leer():
        for item in dibujo["items"]:
            if item[0] == "l" and cruza(item[1], item[2]):
                return True
    # Las anotaciones de tipo línea también pueden contener un tachado.
    for annot in page.annots() or ():
        if annot.type[1].lower() == "line":
            vertices = annot.vertices
            if vertices and len(vertices) == 2 and cruza(vertices[0], vertices[1]):
                return True
    return False


def diagonal_roja_raster(page, fitz, Image):
    """Respaldo conservador para una línea roja sobre la diagonal de la página."""
    z = 650.0 / max(page.rect.width, page.rect.height)
    pix = page.get_pixmap(matrix=fitz.Matrix(z, z), colorspace=fitz.csRGB, alpha=False)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    pixels = im.load()
    w, h = im.size
    for invertida in (False, True):
        exitos = []
        for i in range(4, 97):
            t = i/100.0
            x = round(t*(w-1))
            y = round((1-t if invertida else t)*(h-1))
            found = False
            for xx in range(max(0, x-3), min(w, x+4)):
                for yy in range(max(0, y-3), min(h, y+4)):
                    r,g,b = pixels[xx,yy]
                    if r >= 145 and r-g >= 35 and r-b >= 35:
                        found = True
                        break
                if found:
                    break
            exitos.append(found)
        if sum(exitos) >= .85*len(exitos) and all(sum(exitos[k:k+15]) >= 9 for k in range(0, 76, 15)):
            return True
    return False


def detectar_tachado(page, fitz, Image):
    """Usa la imagen como respaldo si MuPDF no puede leer los vectores."""
    fallo_vectorial = False
    try:
        if diagonal_vectorial(page):
            return True
    except Exception as e:
        # Algunas versiones de PyMuPDF fallan al combinar trazados del PDF.
        # No abortar si la página todavía se puede analizar visualmente.
        fallo_vectorial = True
        LOG.warning("DETECCION VECTORIAL FALLIDA | página %s | %s: %s",
                    page.number + 1, type(e).__name__, e)
    try:
        tachada = diagonal_roja_raster(page, fitz, Image)
    except Exception as e:
        raise RuntimeError("No se pudo detectar el tachado mediante imagen (página {}): {}".format(
            page.number + 1, e)) from e
    if fallo_vectorial:
        LOG.info("RESPALDO IMAGEN | página %s | %s", page.number + 1,
                 "TACHADA" if tachada else "VALIDA")
    return tachada


def render_jpg(page, destino, lado, calidad, fitz, Image, ImageCms):
    zoom = float(lado) / max(page.rect.width, page.rect.height)
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csRGB, alpha=False)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    # MuPDF redondea hacia arriba los límites de la página; corregir si sobra 1 px.
    if max(im.size) != lado:
        im.thumbnail((lado, lado), Image.Resampling.LANCZOS)
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    im.save(str(destino), "JPEG", quality=calidad, subsampling=0, icc_profile=profile)
    with Image.open(str(destino)) as check:
        check.verify()


@contextmanager
def medir_etapa(nombre):
    inicio = time.perf_counter()
    try:
        yield
    finally:
        LOG.info("TIEMPO | %s | %.3f s", nombre, time.perf_counter() - inicio)


def analizar_pdf(pdf, work, ajustes):
    fitz, Image, ImageCms = dependencias()
    agrupados = defaultdict(lambda: {"validas": [], "tachadas": []})
    jpgs = {}
    with fitz.open(str(pdf)) as doc:
        if doc.needs_pass or len(doc) == 0 or not doc.is_pdf:
            raise ValueError("PDF vacío, cifrado o inválido")
        with medir_etapa("PDF CODIGOS Y TACHADOS"):
            for page in doc:
                codigo = codigo_pagina(page, fitz)
                tachada = detectar_tachado(page, fitz, Image)
                agrupados[codigo]["tachadas" if tachada else "validas"].append(page.number)
                LOG.info("PAGINA %s | %s | %s", page.number+1, codigo,
                         "TACHADA" if tachada else "VALIDA")
            for codigo, info in agrupados.items():
                if len(info["validas"]) > 1:
                    raise ValueError("Más de una página válida para " + codigo)
        # Se renderiza y verifica todo antes de copiar/renombrar en red.
        with medir_etapa("PDF GENERAR JPG"):
            for codigo, info in agrupados.items():
                if info["validas"]:
                    destino = work / (codigo + ".jpg")
                    render_jpg(doc[info["validas"][0]], destino, ajustes["lado"],
                               ajustes["calidad"], fitz, Image, ImageCms)
                    jpgs[codigo] = destino
        anulaciones = sorted(c for c, info in agrupados.items() if not info["validas"])
        LOG.info("PDF ANALIZADO | paginas=%s | JPG=%s | anulaciones=%s",
                 len(doc), len(jpgs), len(anulaciones))
    return jpgs, anulaciones


def verificar_jpg(path):
    from PIL import Image
    with Image.open(str(path)) as im:
        if im.format != "JPEG":
            raise ValueError("El archivo no contiene una imagen JPEG")
        im.verify()
    # verify() no siempre comprueba los datos comprimidos por completo.
    with Image.open(str(path)) as im:
        im.load()


def procesar(src, usuario, ds, ajustes, aplicar, indice=None):
    if indice is None:
        indice = IndiceJPG()
    with tempfile.TemporaryDirectory(prefix="distrib_ficha_") as tmp:
        work = Path(tmp)
        with medir_etapa("COPIA TEMPORAL Y VERIFICAR DESTINOS"):
            copia, before, digest = snapshot(src, work, ajustes["espera"])
            verificar_destinos(ds)
        if usuario == "BELEN":
            with medir_etapa("JPG VALIDAR ENTRADA"):
                verificar_jpg(copia)
                codigo, anulado = identificar_jpg_entrada(src)
                LOG.info("JPG BELEN | %s | %s", codigo, "ANULADO" if anulado else "VIGENTE")
            with medir_etapa("BUSCAR COINCIDENCIAS JPG"):
                plan = planificar_jpgs(ds["jpg"], [] if anulado else [codigo],
                                       [codigo] if anulado else [], usuario="BELEN", indice=indice)
            with medir_etapa("VERIFICAR ORIGEN PREVIO"):
                verificar_origen(src, before, digest)
            with medir_etapa("DISTRIBUIR JPG"):
                aplicar_plan_jpgs(plan, {codigo: copia}, aplicar, {codigo: digest})
        else:
            jpgs, anulaciones = analizar_pdf(copia, work, ajustes)
            with medir_etapa("BUSCAR COINCIDENCIAS JPG"):
                plan = planificar_jpgs(ds["jpg"], jpgs, anulaciones, indice=indice)
            with medir_etapa("VERIFICAR ORIGEN PREVIO"):
                verificar_origen(src, before, digest)
            with medir_etapa("DISTRIBUIR PDF"):
                for d in ds["pdf"]:
                    copiar_seguro(copia, d / src.name, aplicar, digest)
            with medir_etapa("DISTRIBUIR JPG"):
                aplicar_plan_jpgs(plan, jpgs, aplicar)
        with medir_etapa("VERIFICAR ORIGEN FINAL Y LIMPIAR TRANSITO"):
            verificar_origen(src, before, digest)
            if aplicar:
                src.unlink()
                LOG.info("TRANSITO ELIMINADO | %s", src)
            else:
                LOG.info("SIMULAR ELIMINACION | %s (solo tras completar operaciones)", src)


@contextmanager
def bloqueo(path):
    with path.open("a+b") as f:
        if f.tell() == 0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Ya hay otra ejecución activa")
        try:
            yield
        finally:
            f.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_UN)


def configurar_log(base):
    base.mkdir(parents=True, exist_ok=True)
    format = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    LOG.setLevel(logging.INFO)
    for h in LOG.handlers[:]:
        LOG.removeHandler(h)
        h.close()
    fh = logging.FileHandler(str(base / ("Historial_" + dt.date.today().isoformat() + ".txt")),
                             encoding="utf-8")
    fh.setFormatter(format)
    LOG.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(format)
    LOG.addHandler(sh)


def examinar(rutas, raiz, modo, ajustes):
    inicio = time.perf_counter()
    aplicar = modo == "aplicar"
    # Encuentra archivos de todas las carpetas configuradas. Orden cronológico
    # para que, si llegan versiones sucesivas, se aplique primero la más antigua.
    cola = []
    fallos = 0
    if raiz.is_dir():
        def error_recorrido(e):
            LOG.warning("No se pudo recorrer una carpeta de tránsito | %s", e)
        for directorio, subdirs, archivos in os.walk(str(raiz), onerror=error_recorrido, followlinks=False):
            if Path(directorio) not in rutas:
                for nombre in archivos:
                    if Path(nombre).suffix.casefold() in (".jpg", ".jpeg", ".pdf"):
                        LOG.warning("ARCHIVO FUERA DE CARPETA FINAL | %s", Path(directorio)/nombre)
    for folder, (usuario, ds) in rutas.items():
        if not folder.is_dir():
            continue
        try:
            for f in folder.iterdir():
                if f.name == ".gitkeep":
                    continue
                if not f.is_file():
                    continue
                if f.is_symlink():
                    LOG.warning("Enlace ignorado | %s", f)
                    continue
                if f.suffix.casefold() not in ({".jpg", ".jpeg"} if usuario == "BELEN" else {".pdf"}):
                    LOG.warning("FORMATO NO ADMITIDO | %s", f)
                    continue
                cola.append((f.stat().st_mtime_ns, str(f).casefold(), f, usuario, ds))
        except OSError as e:
            fallos += 1
            LOG.error("No se pudo examinar %s | %s", folder, e)
    ok = pendientes = 0
    # Si hay operaciones fallidas/pendientes, suspender archivos posteriores que
    # compartan destinos (por producto, por ejemplo). Evita aplicar versiones
    # nuevas antes de una versión antigua pendiente. Las otras rutas continúan.
    bloqueados = set()
    indice = IndiceJPG()
    for _, _, src, user, ds in sorted(cola):
        claves = {os.path.normcase(os.path.abspath(str(d))) for d in ds["jpg"] + ds["pdf"]}
        if claves & bloqueados:
            LOG.warning("PENDIENTE POR ARCHIVO ANTERIOR | %s", src)
            pendientes += 1
            bloqueados.update(claves)
            continue
        LOG.info("ORIGEN | %s", src)
        try:
            with medir_etapa("ARCHIVO TOTAL"):
                procesar(src, user, ds, ajustes, aplicar, indice=indice)
            ok += 1
        except Pendiente as e:
            pendientes += 1
            bloqueados.update(claves)
            LOG.info("PENDIENTE | %s | %s", src, e)
        except Exception as e:
            fallos += 1
            bloqueados.update(claves)
            LOG.exception("ERROR | %s | %s", src, e)
    LOG.info("RESUMEN | %s=%s | pendientes=%s | errores=%s",
             "procesados" if aplicar else "simulados", ok, pendientes, fallos)
    LOG.info("TIEMPO | LOTE TOTAL | %.3f s", time.perf_counter() - inicio)
    return 1 if fallos else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=carpeta_programa()/NOMBRE_INI)
    modos = parser.add_mutually_exclusive_group()
    modos.add_argument("--simular", action="store_const", const="simular", dest="modo")
    modos.add_argument("--aplicar", action="store_const", const="aplicar", dest="modo")
    modos.add_argument("--crear-estructura", action="store_const", const="crear", dest="modo")
    modos.add_argument("--verificar-rutas", action="store_const", const="verificar", dest="modo")
    parser.set_defaults(modo="simular")
    args = parser.parse_args(argv)
    base = args.config.resolve().parent
    configurar_log(base/"Logs")
    try:
        if not args.config.is_file():
            raise FileNotFoundError("Falta el INI privado: " + str(args.config) + ". Copiarlo desde su ubicación local.")
        with bloqueo(base/".distribuidor.lock"):
            raiz, ajustes, reglas = cargar_config(args.config)
            LOG.info("MODO %s | carpeta de tránsito: %s", args.modo.upper(), raiz)
            rutas = expandir_rutas(raiz, reglas, dt.date.today().year,
                                   crear=args.modo in ("aplicar", "crear"))
            if args.modo == "crear":
                LOG.info("ESTRUCTURA LISTA | Carpetas configuradas: %s", len(rutas))
                return 0
            if args.modo == "verificar":
                faltantes = set()
                destinos = {d for _, ds in rutas.values() for d in ds["jpg"]+ds["pdf"]}
                for d in sorted(destinos, key=str):
                    if not d.is_dir():
                        faltantes.add(d)
                        LOG.error("DESTINO INACCESIBLE O INEXISTENTE | %s", d)
                    else:
                        LOG.info("DESTINO EXISTENTE | %s", d)
                LOG.info("DESTINOS UNICOS=%s | FALTANTES=%s", len(destinos), len(faltantes))
                return 1 if faltantes else 0
            if not raiz.is_dir():
                LOG.warning("No existe la carpeta de tránsito; usar --crear-estructura")
                return 1
            return examinar(rutas, raiz, args.modo, ajustes)
    except Exception as e:
        LOG.exception("ERROR GENERAL | %s", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
