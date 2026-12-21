# -*- coding: utf-8 -*-
"""Consulta y conciliación manual de lotes de auditoría pendientes.

No altera estados por defecto. La resolución exige confirmar previamente
el resultado real de la transacción en ambas bases MDB."""
import argparse
from importar_estructuras import leer_config, resolver_ruta
from auditoria_mdb import (abrir_auditoria, listar_lotes_pendientes,
                           resolver_lote_manual)


def main():
    """Muestra los lotes sin conciliar y permite cerrarlos manualmente.

    No modifica estados salvo que se indiquen todas las opciones de
    resolución, incluido --confirmo-verificacion."""
    cli = argparse.ArgumentParser(description='Revision de lotes de auditoria externa')
    cli.add_argument('--resolver', type=int, metavar='ID_LOTE')
    cli.add_argument('--resultado', choices=['APLICADO', 'CANCELADO'])
    cli.add_argument('--operador', default='')
    cli.add_argument('--confirmo-verificacion', action='store_true')
    args = cli.parse_args()
    cfg = leer_config()
    con = abrir_auditoria(
        resolver_ruta(cfg.get('ACCESS', 'ruta_mdb_auditoria')),
        cfg.get('ACCESS', 'driver', fallback='Microsoft Access Driver (*.mdb)'))
    try:
        if args.resolver is not None:
            if not (args.resultado and args.operador.strip() and args.confirmo_verificacion):
                raise RuntimeError('Para resolver se requiere --resultado, --operador y '
                                   '--confirmo-verificacion. Verificar ANTES en Access '
                                   'si los cambios llegaron a la MDB principal.')
            resolver_lote_manual(con, args.resolver, args.resultado, args.operador.strip())
            print('Lote {} conciliado como {} por {}'.format(
                  args.resolver, args.resultado, args.operador))
        filas = listar_lotes_pendientes(con)
        if not filas:
            print('Sin lotes pendientes')
        else:
            print('LOTE | PRODUCTO | ESTADO | OPERACIONES | SNAPSHOT | FECHA')
            for f in filas:
                print('{} | {}-{}-{}-{} | {} | {} | {} | {}'.format(*f))
            print('Estos lotes bloquean nuevas importaciones hasta su conciliacion.')
    finally:
        con.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('ERROR:', exc)
        raise SystemExit(1)
