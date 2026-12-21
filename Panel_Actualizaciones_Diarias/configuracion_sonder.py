"""Configuración externa para los cinco ejecutables de Sonder.

La base, los CSV y el reloj se resuelven desde configuracion.ini.
No usa rutas predeterminadas de producción.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import configparser


@dataclass(frozen=True)
class Rutas:
    base_access: Path
    entradas: Optional[Path]
    base_reloj: Optional[Path]


def leer_configuracion(carpeta_programa: Path, *, requiere_entradas=False, requiere_reloj=False) -> Rutas:
    carpeta_programa = Path(carpeta_programa)
    archivo = carpeta_programa / 'configuracion.ini'
    if not archivo.is_file():
        raise FileNotFoundError(
            f'No se encontró configuracion.ini junto al programa: {archivo}\n'
            'Editá el archivo e indicá las rutas de Access y las entradas.'
        )

    cfg = configparser.ConfigParser(interpolation=None)
    try:
        with archivo.open('r', encoding='utf-8-sig') as f:
            cfg.read_file(f)
    except (OSError, configparser.Error) as exc:
        raise ValueError(f'No se pudo leer {archivo}: {exc}') from exc

    if not cfg.has_section('RUTAS'):
        raise ValueError(f'Falta la sección [RUTAS] en {archivo}')

    def ruta(nombre, *, obligatoria, carpeta=False):
        valor = cfg.get('RUTAS', nombre, fallback='').strip().strip('"')
        if not valor:
            if obligatoria:
                raise ValueError(f'Configurá la ruta "{nombre}" en {archivo}')
            return None
        p = Path(valor).expanduser()
        if not p.is_absolute():
            p = carpeta_programa / p
        p = p.resolve()
        if carpeta:
            if not p.is_dir():
                raise FileNotFoundError(f'La carpeta {nombre} no existe: {p}')
        else:
            if not p.is_file():
                raise FileNotFoundError(f'El archivo {nombre} no existe: {p}')
            if p.suffix.lower() != '.mdb':
                raise ValueError(f'{nombre} debe señalar un archivo .mdb: {p}')
        return p

    base = ruta('base_access', obligatoria=True)
    entradas = ruta('carpeta_actu_stock', obligatoria=requiere_entradas, carpeta=True)
    reloj = ruta('base_reloj', obligatoria=requiere_reloj)
    if requiere_entradas and not (entradas / 'Schema.ini').is_file():
        raise FileNotFoundError(f'No está Schema.ini en la carpeta de entrada: {entradas}')

    return Rutas(base_access=base, entradas=entradas, base_reloj=reloj)
