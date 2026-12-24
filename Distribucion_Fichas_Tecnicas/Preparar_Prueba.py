# -*- coding: utf-8 -*-
"""Crea un entorno LOCAL aislado. No toca las rutas UNC de producción."""
import configparser
import datetime as dt
from pathlib import Path, PureWindowsPath

from Distribuidor_Fichas import NOMBRE_INI, cargar_config, expandir_rutas

base = Path(__file__).resolve().parent
local = base / "PRUEBA"
output = local / NOMBRE_INI
if output.exists():
    raise SystemExit("Ya existe una configuración de prueba. Se conserva sin modificarla.")
cfg = configparser.ConfigParser(interpolation=None)
plantilla = base/NOMBRE_INI
if not plantilla.is_file():
    plantilla = base/"configuracion_distribucion_fichas.ejemplo.ini"
with plantilla.open(encoding="utf-8-sig") as f:
    cfg.read_file(f)
local.mkdir(exist_ok=True)
cfg["GENERAL"]["carpeta_transito"] = str(local/"Distribucion_Fichas_Tecnicas")
cfg["GENERAL"]["segundos_estabilidad"] = "0"
for s in cfg.sections()[1:]:
    for k, v in cfg[s].items():
        win = PureWindowsPath(v)
        if not win.drive.startswith("\\\\"):
            raise SystemExit("Se esperaba una ruta UNC en " + s + "/" + k)
        host_share = win.drive.strip("\\").split("\\")
        cfg[s][k] = str(local.joinpath("Destinos", *host_share, *win.parts[1:]))
with output.open("w", encoding="utf-8-sig") as f:
    cfg.write(f)
raiz, ajustes, reglas = cargar_config(output)
rutas = expandir_rutas(raiz, reglas, dt.date.today().year, crear=True)
for _, ds in rutas.values():
    for dest in ds["pdf"] + ds["jpg"]:
        dest.mkdir(parents=True, exist_ok=True)
print("Configuración local:", output)
print("Carpetas de tránsito:", raiz)
print("Carpetas finales:", local/"Destinos")
print("El INI de producción no fue modificado.")
