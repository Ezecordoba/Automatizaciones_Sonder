# -*- coding: utf-8 -*-
"""Herramienta opcional para comprobar o inicializar la MDB de auditoría.

La inicialización ya es automática durante APLICAR en el importador principal."""
from importar_estructuras import leer_config, resolver_ruta
from auditoria_mdb import asegurar_auditoria


def main():
    """Permite inicializar o verificar la MDB de auditoría sin importar estructuras.

    Es un diagnóstico opcional: el importador ya inicializa auditoría al Aplicar."""
    cfg = leer_config()
    principal = resolver_ruta(cfg.get('ACCESS', 'ruta_mdb'))
    destino = resolver_ruta(cfg.get('ACCESS', 'ruta_mdb_auditoria', fallback=''))
    driver = cfg.get('ACCESS', 'driver', fallback='Microsoft Access Driver (*.mdb)')
    conexion, estado = asegurar_auditoria(destino, driver, ruta_principal=principal, log=print)
    try:
        print('Estado de la MDB de auditoria: {}'.format(estado))
        print('La MDB principal NO fue modificada.')
    finally:
        conexion.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('ERROR: {}'.format(exc))
        raise SystemExit(1)
