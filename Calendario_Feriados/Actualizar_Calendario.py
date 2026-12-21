import configparser
import html
import os
import re
import smtplib
import ssl
import sys
import traceback
from datetime import date, datetime, time, timedelta
from email.message import EmailMessage
from pathlib import Path
import pyodbc
import requests


CARPETA = Path(__file__).resolve().parent
ARCHIVO_CONFIG = CARPETA / "Configuracion_Calendario.ini"
URL_BASE = "https://calendariosnacionales.com/ar/v1/{anio}/nacionales.json"


def cargar_configuracion():
    cfg = configparser.ConfigParser(interpolation=None)
    if not ARCHIVO_CONFIG.is_file():
        raise FileNotFoundError("No existe {}".format(ARCHIVO_CONFIG))
    with ARCHIVO_CONFIG.open("r", encoding="utf-8-sig") as f:
        cfg.read_file(f)

    ruta_mdb = cfg.get("access", "ruta_mdb").strip()
    if not ruta_mdb or ruta_mdb.lower().startswith("c:\\ruta"):
        raise ValueError("Completar [access] ruta_mdb en el archivo INI")

    # Validar la configuracion del mail ANTES de modificar Access.
    mail = cfg["email"]
    for clave in ("smtp_host", "smtp_port", "smtp_usuario", "remitente", "destinatarios"):
        if not mail.get(clave, "").strip():
            raise ValueError("Falta [email] {} en {}".format(clave, ARCHIVO_CONFIG))
    if "@" not in mail.get("smtp_usuario") or "@" not in mail.get("destinatarios"):
        raise ValueError("Configurar correos validos en [email]")
    for clave in ("smtp_usuario", "remitente", "destinatarios"):
        valor = mail.get(clave, "").lower()
        if "tu_cuenta@" in valor or "tu_destino@" in valor or "ejemplo@" in valor:
            raise ValueError("Reemplazar el valor de ejemplo de [email] {}".format(clave))

    password_env = mail.get("password_env", "CALENDARIO_SMTP_PASSWORD").strip()
    if not password_env or not os.environ.get(password_env):
        raise ValueError(
            "No esta configurada la variable de entorno {} con la clave SMTP. "
            "La tarea programada debe ejecutarse con el usuario Windows que la tiene definida."
            .format(password_env)
        )
    seguridad = mail.get("seguridad", "ssl").lower().strip()
    if seguridad not in ("ssl", "starttls"):
        raise ValueError("[email] seguridad debe ser ssl o starttls")
    return cfg, ruta_mdb


def tercer_lunes_de_octubre(anio):
    primero = date(anio, 10, 1)
    primer_lunes = primero + timedelta(days=(0 - primero.weekday()) % 7)
    return primer_lunes + timedelta(days=14)


def descargar_feriados(anio):
    """Retorna dict fecha -> (nombre, origen). Solo 'holidays', no 'nonWorkingDays'."""
    url = URL_BASE.format(anio=anio)
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, dict) or data.get("year") != anio:
        raise ValueError("JSON incorrecto para el anio {}".format(anio))
    eventos = data.get("holidays")
    if not isinstance(eventos, list) or not eventos:
        raise ValueError("El JSON de {} no contiene feriados".format(anio))

    calendario = {}
    for evento in eventos:
        if not isinstance(evento, dict):
            raise ValueError("Evento invalido en el JSON {}".format(anio))
        nombre = evento.get("name")
        fecha_txt = evento.get("date")
        if not isinstance(nombre, str) or not isinstance(fecha_txt, str):
            raise ValueError("Feriado sin fecha o nombre para {}".format(anio))
        dia = date.fromisoformat(fecha_txt)
        if dia.year != anio:
            raise ValueError("Fecha {} fuera del anio {}".format(dia, anio))
        calendario[dia] = (nombre, "API nacional")

    if not calendario:
        raise ValueError("No quedaron feriados validos de {}".format(anio))
    cantidad_api = len(calendario)

    gremial = tercer_lunes_de_octubre(anio)
    if gremial not in calendario:
        calendario[gremial] = ("Dia del Obrero del Vestido (tercer lunes de octubre)", "Gremial")
    else:
        nombre, _ = calendario[gremial]
        calendario[gremial] = (nombre + " / Dia del Obrero del Vestido", "API + gremial")

    print(
        "{}: {} feriados API; gremial {}. Total {} fechas objetivo. generatedAt={}.".format(
            anio, cantidad_api, gremial.isoformat(), len(calendario),
            data.get("generatedAt", "desconocido")
        ), flush=True
    )
    return calendario


def conectar_access(ruta_mdb):
    if not Path(ruta_mdb).is_file():
        raise FileNotFoundError("No existe la base Access: {}".format(ruta_mdb))
    drivers = [d for d in pyodbc.drivers() if "Microsoft Access Driver" in d]
    if not drivers:
        raise RuntimeError("No se encuentra un driver ODBC Access. Disponibles: {}".format(pyodbc.drivers()))
    driver = drivers[0]
    print("Conectando a Access: {} (driver: {})".format(ruta_mdb, driver), flush=True)
    return pyodbc.connect(
        "DRIVER={{{}}};DBQ={};".format(driver, ruta_mdb),
        autocommit=False,
    )


def leer_estado_anio(cursor, anio):
    inicio = datetime(anio, 1, 1)
    fin = datetime(anio + 1, 1, 1)
    cursor.execute(
        "SELECT [Fecha], [Feriado] FROM [Calendario] "
        "WHERE [Fecha] >= ? AND [Fecha] < ? ORDER BY [Fecha]",
        inicio, fin
    )
    estado = []
    for fecha, marcado in cursor.fetchall():
        if fecha is None:
            raise ValueError("Calendario tiene fecha NULL en el rango del anio {}".format(anio))
        dia = fecha.date() if isinstance(fecha, datetime) else fecha
        estado.append((dia, bool(marcado)))
    return estado


def actualizar_anio(conexion, anio, calendario):
    """Anade feriados sin borrar previos. COMMIT por anio. Retorna resumen."""
    cursor = conexion.cursor()
    try:
        previo = leer_estado_anio(cursor, anio)
        if not previo:
            raise ValueError("No hay registros de {} en Calendario. No se insertan fechas nuevas.".format(anio))

        disponibles = {dia for dia, _ in previo}
        objetivos = set(calendario)
        faltantes = objetivos - disponibles
        if faltantes:
            raise ValueError(
                "Faltan fechas en Access para {} (NO se insertaron): {}".format(
                    anio, ", ".join(d.strftime("%d/%m/%Y") for d in sorted(faltantes))
                )
            )

        # Se conservan TODAS las fechas existentes con Feriado=True,
        # incluso las semanas de cierre y las marcadas a mano.
        previas_true = {dia for dia, flag in previo if flag}
        filas_previas_false = {dia for dia, flag in previo if not flag}
        a_marcar = objetivos & filas_previas_false

        for dia in sorted(a_marcar):
            desde = datetime.combine(dia, time.min)
            hasta = desde + timedelta(days=1)
            cursor.execute(
                "UPDATE [Calendario] SET [Feriado] = -1 "
                "WHERE [Fecha] >= ? AND [Fecha] < ? "
                "AND ([Feriado] = 0 OR [Feriado] IS NULL)",
                desde, hasta
            )

        # Verificar valores REALES en Access antes de confirmar.
        final = leer_estado_anio(cursor, anio)
        if len(final) != len(previo):
            raise RuntimeError("La cantidad de filas de Calendario cambio durante {}".format(anio))
        final_true = {dia for dia, flag in final if flag}
        esperado_true = previas_true | objetivos
        if final_true != esperado_true or any(dia in objetivos and not flag for dia, flag in final):
            raise RuntimeError(
                "Validacion de feriados de {} fallida: faltan={}, extras={}".format(
                    anio, sorted(esperado_true - final_true), sorted(final_true - esperado_true)
                )
            )

        # Se comprueba que nunca haya pasado de True a False ninguna fila.
        previo_ordenado = sorted(previo)
        final_ordenado = sorted(final)
        if any(antes[1] and not despues[1]
               for antes, despues in zip(previo_ordenado, final_ordenado)):
            raise RuntimeError("Se detecto un Feriado=True desmarcado durante {}".format(anio))

        nuevas_fechas = sorted(objetivos - previas_true)
        # En el caso inusual de registros duplicados de un mismo dia, informar
        # tambien las fechas cuyas filas False se completaron.
        cambios = [(d, calendario[d][0], calendario[d][1]) for d in sorted(a_marcar)]
        preservadas_personalizadas = len(previas_true - objetivos)
        conexion.commit()

        print(
            "COMMIT {}: {} fecha(s) nuevas, {} fecha(s) ya marcadas de la API/gremio, "
            "{} preexistentes fuera de la API preservadas, {} fecha(s) procesadas.".format(
                anio, len(nuevas_fechas), len(previas_true & objetivos),
                preservadas_personalizadas, len(cambios)
            ), flush=True
        )
        for dia, nombre, origen in cambios:
            print("  MARCADO {} | {} | {}".format(dia.strftime("%d/%m/%Y"), origen, nombre), flush=True)

        return {
            "anio": anio,
            "objetivos": len(objetivos),
            "nuevas": len(nuevas_fechas),
            "ya_marcadas": len(previas_true & objetivos),
            "anteriores_preservadas": preservadas_personalizadas,
            "cambios": cambios,
            "filas_totales": len(final),
        }

    except Exception:
        conexion.rollback()
        print("ROLLBACK {}: se deshicieron los cambios de ese anio.".format(anio), flush=True)
        raise
    finally:
        cursor.close()


def generar_html(estado, anio, resultados, incidencias, error_fatal, inicio, fin):
    paleta = {
        "OK": ("#e7f5ef", "#187447", "Proceso completado"),
        "PARCIAL": ("#fff3db", "#956000", "Proceso completado con advertencias"),
        "ERROR": ("#fce8e8", "#a51c30", "Error durante el proceso"),
    }
    fondo, tinta, titulo_estado = paleta[estado]
    total_nuevas = sum(r["nuevas"] for r in resultados)
    total_objetivos = sum(r["objetivos"] for r in resultados)

    def e(valor):
        return html.escape(str(valor), quote=True)

    estilo_td = "padding:10px 12px;border-bottom:1px solid #e5eaf0;font-size:13px;color:#273343;"
    estilo_th = "padding:10px 12px;background:#f1f4f8;text-align:left;font-size:12px;color:#526274;"
    resumen_filas = "".join(
        "<tr><td style='{st}'><b>{y}</b></td><td style='{st}'>{o}</td>"
        "<td style='{st}'>{n}</td><td style='{st}'>{p}</td><td style='{st}'>{a}</td></tr>".format(
            st=estilo_td, y=r["anio"], o=r["objetivos"], n=r["nuevas"],
            p=r["ya_marcadas"], a=r["anteriores_preservadas"]
        ) for r in resultados
    )
    if not resumen_filas:
        resumen_filas = "<tr><td colspan='5' style='{}'>No se confirmaron actualizaciones.</td></tr>".format(estilo_td)

    detalle_filas = "".join(
        "<tr><td style='{st}'>{y}</td><td style='{st}'>{f}</td>"
        "<td style='{st}'>{n}</td><td style='{st}'>{o}</td></tr>".format(
            st=estilo_td, y=r["anio"], f=d.strftime("%d/%m/%Y"),
            n=e(nombre), o=e(origen)
        ) for r in resultados for d, nombre, origen in r["cambios"]
    )
    if not detalle_filas:
        detalle_filas = "<tr><td colspan='4' style='{}'>No hubo fechas nuevas para marcar.</td></tr>".format(estilo_td)

    bloque_errores = ""
    for elemento in incidencias:
        bloque_errores += (
            "<div style='margin:14px 0;padding:12px;background:#fff7e6;border-left:4px solid #d58a00'>"
            "<b>{}</b><pre style='white-space:pre-wrap;font-family:Consolas,monospace;"
            "font-size:11px;line-height:1.5'>{}</pre></div>"
        ).format(e(elemento["titulo"]), e(elemento["traceback"]))
    if error_fatal:
        bloque_errores += (
            "<div style='margin:14px 0;padding:12px;background:#fff0f0;border-left:4px solid #b12a32'>"
            "<b>Error principal y traceback</b><pre style='white-space:pre-wrap;"
            "font-family:Consolas,monospace;font-size:11px;line-height:1.5'>{}</pre></div>"
        ).format(e(error_fatal))

    return """<!doctype html>
<html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'></head>
<body style='margin:0;padding:24px 10px;background:#f3f6fa;color:#243244;font-family:Arial,Helvetica,sans-serif'>
<table role='presentation' cellpadding='0' cellspacing='0' width='100%' style='max-width:760px;margin:auto;background:#fff;border:1px solid #e0e5ec;border-radius:12px'>
<tr><td style='padding:24px 28px;background:#162b45;color:#fff;border-radius:12px 12px 0 0'>
<div style='font-size:12px;letter-spacing:2px;text-transform:uppercase;opacity:.8'>SONDER</div>
<h1 style='font-size:24px;margin:10px 0 0'>Calendario de feriados</h1>
</td></tr>
<tr><td style='padding:24px 28px'>
<div style='background:{fondo};color:{tinta};padding:13px 16px;border-radius:8px;font-size:15px;font-weight:bold'>{estado_titulo}</div>
<p style='font-size:13px;color:#697787;margin:14px 0 22px'>Anios previstos: {anio} y {siguiente}</p>
<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='margin-bottom:22px'>
<tr><td style='padding:14px;background:#f5f8fb;border-radius:8px'>
<div style='font-size:12px;color:#6c7d8e'>Nuevas fechas marcadas</div><div style='font-size:30px;font-weight:bold;color:#172e4c'>{total_nuevas}</div>
</td><td width='12'></td><td style='padding:14px;background:#f5f8fb;border-radius:8px'>
<div style='font-size:12px;color:#6c7d8e'>Feriados objetivo verificados</div><div style='font-size:30px;font-weight:bold;color:#172e4c'>{total_objetivos}</div>
</td></tr></table>
<h2 style='font-size:16px;color:#172e4c'>Resumen por anio</h2>
<table width='100%' cellpadding='0' cellspacing='0' style='border-collapse:collapse'>
<tr><th style='{th}'>Anio</th><th style='{th}'>Objetivo</th><th style='{th}'>Nuevos</th><th style='{th}'>Ya marcados</th><th style='{th}'>Otros conservados</th></tr>
{resumen_filas}</table>
<h2 style='font-size:16px;color:#172e4c;margin-top:26px'>Fechas marcadas en esta ejecucion</h2>
<table width='100%' cellpadding='0' cellspacing='0' style='border-collapse:collapse'>
<tr><th style='{th}'>Anio</th><th style='{th}'>Fecha</th><th style='{th}'>Descripcion</th><th style='{th}'>Origen</th></tr>
{detalle_filas}</table>
{errores}
</td></tr>
</table></body></html>""".format(
        fondo=fondo, tinta=tinta, estado_titulo=e(titulo_estado),
        anio=anio, siguiente=anio + 1,
        total_nuevas=total_nuevas, total_objetivos=total_objetivos,
        th=estilo_th, resumen_filas=resumen_filas, detalle_filas=detalle_filas,
        errores=bloque_errores,
    )


def enviar_correo(cfg, estado, anio, resultados, incidencias, fatal, inicio, fin):
    mail = cfg["email"]
    destinos = [x.strip() for x in mail["destinatarios"].replace(";", ",").split(",") if x.strip()]
    host = mail["smtp_host"].strip()
    port = int(mail["smtp_port"])
    user = mail["smtp_usuario"].strip()
    password = os.environ[mail.get("password_env", "CALENDARIO_SMTP_PASSWORD").strip()]
    remitente = mail["remitente"].strip()
    seguridad = mail.get("seguridad", "ssl").lower().strip()
    total_nuevas = sum(r["nuevas"] for r in resultados)

    msg = EmailMessage()
    msg["Subject"] = "Actualizacion del Calendario de Feriados: {} | {} y {} |".format(
        estado, anio, anio + 1
    )
    msg["From"] = remitente
    msg["To"] = ", ".join(destinos)
    texto = [
        "Actualizacion del Calendario de Feriados - Estado: {}".format(estado),
        "Anios: {} y {}".format(anio, anio + 1),
        "Nuevas fechas marcadas: {}".format(total_nuevas),
        "",
    ]
    for r in resultados:
        texto.append("{}: {} fechas nuevas, {} ya marcadas; {} otras marcas preservadas.".format(
            r["anio"], r["nuevas"], r["ya_marcadas"], r["anteriores_preservadas"]
        ))
        texto += ["  {} - {} ({})".format(d.strftime("%d/%m/%Y"), n, o)
                  for d, n, o in r["cambios"]]
    if incidencias:
        texto.append("\nADVERTENCIAS Y TRACEBACKS:")
        for item in incidencias:
            texto.extend([item["titulo"], item["traceback"]])
    if fatal:
        texto.extend(["\nERROR Y TRACEBACK:", fatal])

    msg.set_content("\n".join(texto))
    msg.add_alternative(
        generar_html(estado, anio, resultados, incidencias, fatal, inicio, fin),
        subtype="html",
    )

    contexto = ssl.create_default_context()
    timeout = 30
    if seguridad == "ssl":
        with smtplib.SMTP_SSL(host, port, timeout=timeout, context=contexto) as smtp:
            smtp.login(user, password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as smtp:
            smtp.ehlo()
            smtp.starttls(context=contexto)
            smtp.ehlo()
            smtp.login(user, password)
            smtp.send_message(msg)
    print("Correo {} enviado a {}".format(estado, ", ".join(destinos)), flush=True)


def ejecutar():
    inicio = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M:%S %z")
    anio = date.today().year
    resultados = []
    incidencias = []
    fatal = None
    cfg = None
    try:
        cfg, ruta_mdb = cargar_configuracion()
        print("Inicio: {}. Anio actual={}, siguiente={}.".format(inicio, anio, anio + 1), flush=True)

        # Obligatorio: si falla, NO se modifica Access.
        calendario_actual = descargar_feriados(anio)

        # Opcional: si falla, se actualiza igualmente el anio actual.
        calendario_siguiente = None
        try:
            calendario_siguiente = descargar_feriados(anio + 1)
        except Exception:
            tb = traceback.format_exc()
            print("AVISO: no se descargo el anio siguiente.\n{}".format(tb), flush=True)
            incidencias.append({
                "titulo": "No se pudo descargar el calendario de {}".format(anio + 1),
                "traceback": tb,
            })

        conexion = conectar_access(ruta_mdb)
        try:
            resultados.append(actualizar_anio(conexion, anio, calendario_actual))
            if calendario_siguiente is not None:
                try:
                    resultados.append(actualizar_anio(conexion, anio + 1, calendario_siguiente))
                except Exception:
                    tb = traceback.format_exc()
                    print("AVISO: no se pudo actualizar el anio siguiente.\n{}".format(tb), flush=True)
                    incidencias.append({
                        "titulo": "No se pudo actualizar Access para {}".format(anio + 1),
                        "traceback": tb,
                    })
        finally:
            conexion.close()
    except Exception:
        fatal = traceback.format_exc()
        print("ERROR FATAL:\n{}".format(fatal), flush=True)

    fin = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M:%S %z")
    estado = "ERROR" if fatal else ("PARCIAL" if incidencias else "OK")
    print("FINAL: {}. {} fecha(s) nueva(s) confirmadas.".format(
        estado, sum(r["nuevas"] for r in resultados)), flush=True
    )

    # Intentar el correo incluso cuando falla la descarga o la escritura en Access.
    if cfg is not None:
        try:
            enviar_correo(cfg, estado, anio, resultados, incidencias, fatal, inicio, fin)
        except Exception:
            print("ERROR EN EL ENVIO DEL EMAIL:\n{}".format(traceback.format_exc()), flush=True)
            return 2
    else:
        print("No se envio email porque no se pudo cargar la configuracion de correo.", flush=True)
    return 1 if fatal else 0  # PARCIAL es 0: el anio actual pudo actualizarse.


if __name__ == "__main__":
    sys.exit(ejecutar())


