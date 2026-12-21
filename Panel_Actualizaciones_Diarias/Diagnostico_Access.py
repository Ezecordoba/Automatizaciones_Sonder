"""Diagnóstico de componentes Access (no lee ni escribe datos de la empresa)."""
import platform
import struct
import sys


def main():
    print("=== SONDER | DIAGNOSTICO DE ACCESS | SOLO LECTURA ===")
    print("Sistema:", platform.platform())
    print("Python empaquetado:", sys.version.split()[0])
    print("Arquitectura del ejecutable:", struct.calcsize("P") * 8, "bits")

    try:
        import pyodbc
        drivers = pyodbc.drivers()
        compatibles = [d for d in drivers if "Access" in d]
        print("\nDrivers ODBC de Access:", compatibles or "NINGUNO")
    except Exception as exc:
        print("\nERROR comprobando ODBC:", repr(exc))

    # [COMPATIBILIDAD ACCESS 32 BITS] Comprobar los dos motores sin abrir .mdb.
    for progid in ("DAO.DBEngine.120", "DAO.DBEngine.36"):
        try:
            import win32com.client
            motor = win32com.client.Dispatch(progid)
            print(progid + ": DISPONIBLE")
            motor = None
        except Exception as exc:
            print(progid + ": NO DISPONIBLE", repr(exc))

    print("\nEl diagnóstico NO abrió ni modificó ninguna base de datos.")
    try:
        input("Presioná Enter para cerrar...")
    except EOFError:
        pass


if __name__ == "__main__":
    main()
