# -*- coding: utf-8 -*-
"""Preparacion de carpetas del importador Sonder.

Se ejecuta al iniciar el panel y al usar la interfaz de linea de comandos.
Solo prepara directorios; NO crea la base de datos principal ni la MDB de
 auditoria, NO modifica planillas y NO borra archivos existentes.
"""
from pathlib import Path


def carpeta_de_salida(configuracion, nombre, predeterminada):
    """Resuelve una carpeta configurable o la ubicacion actual del programa.

    Las claves opcionales se leen de [ORIGEN] en configuracion.ini.
    Las rutas relativas se resuelven respecto del .exe (o del script en modo .py).
    """
    from importar_estructuras import directorio_app, resolver_ruta

    texto = configuracion.get('ORIGEN', nombre, fallback='').strip()
    if texto:
        return Path(resolver_ruta(texto)).resolve()
    return (directorio_app() / predeterminada).resolve()


def inicializar_carpetas(configuracion=None):
    """Crea las carpetas necesarias y devuelve un diccionario con sus rutas.

    Crea, si faltan: entrada, destino de procesados (cuando esta configurado),
    control JSON, logs, reportes y carpeta contenedora de la MDB de auditoria.

    NO crea ninguna MDB. No crea la carpeta de la MDB principal. Tampoco crea
    carpetas de hojas internas de Excel ni borra o altera los archivos existentes.

    Lanza un error descriptivo si falta ORIGEN.carpeta, si hay rutas invalidas
    o si Windows deniega permisos para crear una carpeta.
    """
    from importar_estructuras import leer_config, resolver_ruta

    cfg = configuracion if configuracion is not None else leer_config()
    texto_origen = cfg.get('ORIGEN', 'carpeta', fallback='').strip()
    if not texto_origen:
        raise ValueError('Falta [ORIGEN] carpeta en configuracion.ini')

    origen = Path(resolver_ruta(texto_origen)).resolve()
    texto_procesados = cfg.get('ORIGEN', 'carpeta_procesados', fallback='').strip()
    procesados = (Path(resolver_ruta(texto_procesados)).resolve()
                  if texto_procesados else None)

    # Misma ubicacion que gestion_hojas.ruta_avance(). No abrimos ni
    # modificamos el JSON durante la inicializacion.
    texto_control = cfg.get('ORIGEN', 'carpeta_control', fallback='').strip()
    control = (Path(resolver_ruta(texto_control)).resolve()
               if texto_control else origen.parent / 'Control_Importador')
    if control == origen:
        raise ValueError('[ORIGEN] carpeta_control debe ser distinta de carpeta')
    logs = carpeta_de_salida(cfg, 'carpeta_logs', 'logs')
    reportes = carpeta_de_salida(cfg, 'carpeta_reportes', 'reportes')

    rutas = {
        'entrada': origen,
        'control': control,
        'logs': logs,
        'reportes': reportes,
    }
    if procesados is not None:
        if procesados == origen:
            raise ValueError('[ORIGEN] carpeta_procesados no puede ser igual a carpeta')
        rutas['procesados'] = procesados

    texto_auditoria = cfg.get('ACCESS', 'ruta_mdb_auditoria', fallback='').strip()
    if texto_auditoria:
        archivo_auditoria = Path(resolver_ruta(texto_auditoria)).resolve()
        if archivo_auditoria.suffix.lower() != '.mdb':
            raise ValueError('[ACCESS] ruta_mdb_auditoria debe terminar en .mdb')
        texto_principal = cfg.get('ACCESS', 'ruta_mdb', fallback='').strip()
        if texto_principal:
            archivo_principal = Path(resolver_ruta(texto_principal)).resolve()
            if archivo_auditoria == archivo_principal:
                raise ValueError('La MDB de auditoria no puede ser la MDB principal')
        rutas['auditoria'] = archivo_auditoria.parent

    # Validar conflictos ANTES de comenzar a crear directorios.
    for nombre, ruta in rutas.items():
        if ruta.exists() and not ruta.is_dir():
            raise RuntimeError('La ruta de {} existe, pero no es una carpeta: {}'.format(
                nombre, ruta))

    for nombre, ruta in rutas.items():
        try:
            ruta.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise RuntimeError('No se pudo preparar la carpeta de {}: {}. {}'.format(
                nombre, ruta, exc)) from exc

    return rutas
