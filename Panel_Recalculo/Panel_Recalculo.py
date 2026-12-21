
import configparser
import json
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

# Layout idéntico a Panel_Actualizaciones: una subcarpeta --onedir por EXE.
# El INI, los logs y el estado quedan un nivel encima del ejecutable del panel.
CARPETA = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
           else Path(__file__).resolve().parent)
if getattr(sys, 'frozen', False) and CARPETA.name == Path(sys.executable).stem:
    CARPETA = CARPETA.parent
ARCHIVO_INI = CARPETA / 'configuracion.ini'
SCRIPTS = {i: CARPETA / ('Recalculo_Boton%d.py' % i) for i in range(1, 5)}
EXES_DEFECTO = {i: 'Recalculo_Boton{0}/Recalculo_Boton{0}.exe'.format(i)
                 for i in range(1, 5)}
NOMBRES = {
    1: ('Materiales textiles', 'Cantidades y depuración'),
    2: ('Actualizar precios', 'Último precio de los materiales'),
    3: ('Hilos', 'Cálculo, generación y precios de hilo'),
    4: ('Costos', 'Costos directos, indirectos y finales'),
}
MAX_B4_BYTES = 1_800_000_000  # 1,80 GB decimales
MARGEN_DISCO = 512 * 1024 * 1024
CARPETA_LOGS = CARPETA / 'logs'
CARPETA_LOGS.mkdir(exist_ok=True)
ESTADO_JSON = CARPETA_LOGS / 'Estado_Panel_Recalculo.json'
LOG_PANEL = CARPETA_LOGS / 'Panel_Recalculo.log'


def leer_configuracion():
    """Lee configuracion.ini sin interpolación de %, útil en rutas de Windows.

    Nunca crea rutas de producción ficticias. Las relativas comienzan en CARPETA.
    """
    opciones = configparser.ConfigParser(interpolation=None)
    if not ARCHIVO_INI.is_file():
        raise RuntimeError('Falta configuracion.ini junto a la carpeta del panel: {}'.format(ARCHIVO_INI))
    opciones.read(str(ARCHIVO_INI), encoding='utf-8-sig')
    if not opciones.has_section('RUTAS') or not opciones.get('RUTAS', 'base_access', fallback='').strip():
        raise RuntimeError('Indicá [RUTAS] base_access en configuracion.ini')
    return opciones


def ruta_desde_ini(cadena):
    """Interpreta rutas absolutas o relativas a la carpeta de distribución."""
    ruta = Path(cadena.strip().strip('"'))
    if not ruta.is_absolute():
        ruta = CARPETA / ruta
    return ruta.resolve()


def comando_del_boton(numero, base, opciones):
    """Prioriza EXE --onedir configurado; en desarrollo permite un PY x86.

    En un ejecutable empaquetado jamás invoca sys.executable como intérprete:
    sería el propio Panel_Recalculo.exe y produciría una recursión.
    """
    valor = opciones.get('EJECUTABLES', 'boton_{}'.format(numero), fallback=EXES_DEFECTO[numero])
    ejecutable = ruta_desde_ini(valor)
    if ejecutable.is_file():
        if ejecutable.suffix.lower() != '.exe':
            raise RuntimeError('Para el Botón {} se esperaba un ejecutable .exe en el INI.'.format(numero))
        comando = [str(ejecutable), '--base', str(base), '--aplicar']
        if numero == 1:
            # Omitir el escaneo costoso incluso en compilaciones del Boton 1
            # que aun conserven la bandera anterior como optativa.
            comando.append('--sin-reporte-duplicados')
        if numero == 4:
            # Configuracion operativa adoptada: escritura masiva y horno diferencial.
            # No depende de herramientas externas de comparacion.
            comando += ['--indirectos', 'precarga', '--escritura', 'masiva',
                        '--horno-diferencial', '--aplicar-optimizado']
        return comando
    if getattr(sys, 'frozen', False):
        raise FileNotFoundError('No existe ejecutable del Botón {}: {}'.format(numero, ejecutable))
    script = SCRIPTS[numero]
    if not script.is_file():
        raise FileNotFoundError('No existe el .exe configurado ni el .py del Botón {}.'.format(numero))
    python = elegir_python()
    comando = [str(python), '-u', str(script), '--base', str(base), '--aplicar']
    if numero == 1:
        comando.append('--sin-reporte-duplicados')
    if numero == 4:
        comando += ['--indirectos', 'precarga', '--escritura', 'masiva',
                    '--horno-diferencial', '--aplicar-optimizado']
    return comando


def rotulo_boton(numero):
    """Nombre del botón para títulos legibles en consola y archivo de eventos."""
    return 'BOTÓN {} - {}'.format(numero, NOMBRES[numero][0])


def titulo_evento(tipo, numero, duracion=None):
    """Genera una cabecera visible para delimitar cada ejecución por botón."""
    # Los encabezados grandes se reservan para el comienzo y fin de boton.
    texto = '{} | {}'.format(rotulo_boton(numero), tipo)
    if duracion is not None:
        texto += ' | {:.2f} s'.format(duracion)
    return '{} {} {}'.format('=' * 20, texto, '=' * 20)


def marca_tiempo():
    """Devuelve la fecha/hora local utilizada para todos los eventos del panel."""
    return datetime.now().strftime('%d/%m/%Y %H:%M:%S')


def guardar_estado(datos):
    """Escribe un marcador de ejecución de manera atómica para recuperación."""
    temporal = ESTADO_JSON.with_suffix('.json.tmp')
    with temporal.open('w', encoding='utf-8') as salida:
        json.dump(datos, salida, ensure_ascii=False, indent=2)
    os.replace(str(temporal), str(ESTADO_JSON))


def leer_estado():
    """Recupera el último estado; no reanuda automáticamente procesos incompletos."""
    if not ESTADO_JSON.is_file():
        return {}
    try:
        with ESTADO_JSON.open('r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {'estado': 'ERROR_ESTADO', 'mensaje': 'No se pudo leer el marcador de estado'}


def validar_ruta_base(ruta):
    """Bloquea MDB inexistentes, recursos de red, archivos de bloqueo y destinos peligrosos."""
    texto = str(ruta).strip()
    base = Path(texto).resolve()
    if not base.is_file() or base.suffix.lower() != '.mdb' or 'gesina' not in base.stem.lower():
        raise RuntimeError('Seleccioná una base local existente gesina*.mdb.')
    valor = str(base).lower()
    if base.with_suffix('.ldb').exists() or base.with_suffix('.laccdb').exists():
        raise RuntimeError('La base parece abierta. Cerrá Access antes de continuar.')
    if base.stat().st_size <= 0:
        raise RuntimeError('La MDB está vacía.')
    return base


def comprobar_limite_b4(base):
    """Impide iniciar el botón 4 si la MDB mide 1,800 GB o más; no controla durante el proceso."""
    tam = base.stat().st_size
    if tam >= MAX_B4_BYTES:
        raise RuntimeError(
            'Antes del Botón 4 debés COMPACTAR Y REPARAR la base en Access. '
            'Tamaño actual: {:.3f} GB; límite estricto: menos de 1,800 GB.'
            .format(tam / 1e9))
    return tam


def elegir_python():
    """Prefiere el intérprete x86 del proyecto y conserva los parámetros de los motores."""
    candidatos = [CARPETA / '.venv_38_32' / 'Scripts' / 'python.exe',
                  CARPETA.parent / '.venv_38_32' / 'Scripts' / 'python.exe']
    if struct.calcsize('P') * 8 == 32:
        candidatos.append(Path(sys.executable))
    for candidato in candidatos:
        if candidato.is_file():
            return candidato
    raise RuntimeError('No se encontró Python de 32 bits. Ubicá .venv_38_32 junto al panel.')


def copiar_respaldo_con_cancelacion(base, destino, detener):
    """Copia la MDB con fsync; elimina cualquier respaldo incompleto."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = Path(str(destino) + '.part')
    try:
        with base.open('rb') as lectura, parcial.open('xb') as salida:
            while True:
                if detener.is_set():
                    raise InterrupcionSolicitada('Detenido durante el respaldo')
                bloque = lectura.read(8 * 1024 * 1024)
                if not bloque:
                    break
                salida.write(bloque)
            salida.flush()
            os.fsync(salida.fileno())
        if parcial.stat().st_size != base.stat().st_size:
            raise RuntimeError('El respaldo no tiene el mismo tamaño que la MDB original.')
        shutil.copystat(str(base), str(parcial))
        os.replace(str(parcial), str(destino))
        return destino
    finally:
        if parcial.exists():
            try:
                parcial.unlink()
            except OSError:
                pass


class InterrupcionSolicitada(Exception):
    """Señala una cancelación explícita del usuario, sin iniciar el siguiente botón."""


class RecuperacionInsegura(RuntimeError):
    """La restauración no se completó y debe intervenirse antes de reejecutar."""


def restaurar_respaldo(base, respaldo, tamano_esperado=None):
    """Restaura la MDB previa al botón sin dejar el archivo dañado como activo.

    Precondiciones: el proceso hijo ya terminó; Access no mantiene bloqueada
    la base; respaldo y base están en el mismo volumen. Se comprueba el respaldo
    ANTES de tocar la MDB y se aparta la base fallida mediante renombrado para
    poder recuperarla si el segundo renombrado falla.

    Tras confirmar la reposición, elimina la MDB fallida apartada. La función
    no deja un respaldo separado cuando funciona: ahora es la propia MDB base.
    Si la restauración falla, preserva el respaldo y explica cómo recuperarlo.
    """
    base = Path(base).resolve()
    respaldo = Path(respaldo).resolve()
    if base == respaldo:
        raise RecuperacionInsegura('El respaldo coincide con la ruta de la MDB original.')
    if base.suffix.lower() != '.mdb' or respaldo.suffix.lower() != '.mdb':
        raise RecuperacionInsegura('La MDB o el respaldo no tiene extensión .mdb.')
    if not respaldo.is_file() or respaldo.stat().st_size <= 0:
        raise RecuperacionInsegura('No existe un respaldo completo: {}'.format(respaldo))
    if tamano_esperado is not None and respaldo.stat().st_size != int(tamano_esperado):
        raise RecuperacionInsegura('El tamaño del respaldo no coincide con la MDB previa: {}'.format(respaldo))
    if base.with_suffix('.ldb').exists() or base.with_suffix('.laccdb').exists():
        raise RecuperacionInsegura('La MDB está bloqueada. Cerrá Access antes de restaurar.')
    # El archivo previo ya fue copiado íntegro y fsync() se realizó al crear
    # el respaldo. Si una falla ocurre aquí, el archivo previo nunca se borra.
    fallida = base.with_name(base.stem + '_FALLIDA_' +
                            datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.mdb')
    apartada = False
    try:
        if base.exists():
            os.rename(str(base), str(fallida))
            apartada = True
        # Misma partición; renombrar evita una segunda copia de ~1,5 GB.
        os.rename(str(respaldo), str(base))
    except Exception as exc:
        # Si no fue posible publicar el respaldo, se intenta deshacer el
        # primer renombrado, sin reemplazar ni borrar el respaldo.
        if apartada and fallida.exists() and not base.exists():
            try:
                os.rename(str(fallida), str(base))
            except OSError:
                raise RecuperacionInsegura(
                    'Fallo restauración y también la vuelta atrás. MDB fallida: {}. '
                    'Respaldo intacto: {}. Causa: {}'.format(fallida, respaldo, exc)) from exc
        raise RecuperacionInsegura('No se pudo restaurar; respaldo intacto en {}. Causa: {}'.format(
            respaldo, exc)) from exc

    # Después de mover el respaldo comprobamos que realmente quedó disponible.
    if not base.is_file() or base.stat().st_size <= 0 or (
            tamano_esperado is not None and base.stat().st_size != int(tamano_esperado)):
        # No eliminar el archivo de recuperación si el resultado es anómalo.
        raise RecuperacionInsegura('La MDB restaurada no superó la validación básica: {}'.format(base))

    advertencia = ''
    if apartada and fallida.exists():
        try:
            fallida.unlink()
        except OSError as exc:
            advertencia = 'MDB fallida apartada (borrado pendiente): {} ({})'.format(fallida, exc)
    return advertencia


class PanelRecalculo(tk.Tk):
    """Ventana principal, cola de eventos, ejecución supervisada y recuperación."""
    def __init__(self):
        """Inicializa tarjetas, consola, rutas externas y estado recuperable."""
        super().__init__()
        self.title('Panel de recálculo')
        self.geometry('1200x640')
        self.minsize(1200, 620)
        self.configure(bg='#1D2329')
        self.eventos = queue.Queue()
        self.detener = threading.Event()
        self.trabajando = False
        self.proceso = None
        self.boton_actual = None
        self.badges = {}
        self.acciones = []
        self.recuperacion_pendiente = None
        self.estado_general = tk.StringVar(value='Listo')
        self.detalle = tk.StringVar(value='Elegí la base de datos')
        try:
            self.opciones = leer_configuracion()
            base_inicial = str(ruta_desde_ini(self.opciones.get('RUTAS', 'base_access')))
            self.error_inicial = None
        except Exception as exc:
            self.opciones = None
            base_inicial = ''
            self.error_inicial = str(exc)
        self.ruta = tk.StringVar(value=base_inicial)
        self._estilos()
        self._dibujar()
        self.update_idletasks()
        ancho_minimo = max(1200, self.winfo_reqwidth())
        alto_minimo = max(620, self.winfo_reqheight())
        self.minsize(ancho_minimo, alto_minimo)
        self.geometry('{}x{}'.format(max(1200, ancho_minimo), max(640, alto_minimo)))
        self._restaurar_estado()
        if self.error_inicial:
            self._escribir('{} | ERROR CONFIGURACIÓN | {}'.format(marca_tiempo(), self.error_inicial))
        self.after(100, self._leer_eventos)
        self.protocol('WM_DELETE_WINDOW', self._cerrar)

    def _estilos(self):
        """Tema oscuro sin dependencias: compatible con la distribución Tkinter."""
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('.', font=('Segoe UI', 10), background='#242424',
                        foreground='#E8EAED', bordercolor='#424242',
                        lightcolor='#424242', darkcolor='#424242')
        for name, color in [('App', '#1D2329'), ('Side', '#292929'),
                            ('Card', '#252C32'), ('Console', '#191919')]:
            style.configure(name + '.TFrame', background=color)
        for name, bg, fg, font in [
                ('Header', '#1D2329', '#F5F5F5', ('Segoe UI', 23, 'bold')),
                ('Sub', '#1D2329', '#A4A9B1', ('Segoe UI', 10)),
                ('Brand', '#292929', '#FFFFFF', ('Segoe UI', 18, 'bold')),
                ('Side', '#292929', '#A4A9B1', ('Segoe UI', 9)),
                ('CardTitle', '#303030', '#ECEFF3', ('Segoe UI', 11, 'bold')),
                ('CardDesc', '#303030', '#A9AFB8', ('Segoe UI', 9)),
                ('Small', '#303030', '#78BCEA', ('Segoe UI', 9)),
                ('Section', '#303030', '#C0C5CC', ('Segoe UI', 9, 'bold'))]:
            style.configure(name + '.TLabel', background=bg, foreground=fg, font=font)
        style.configure('TButton', background='#3A3A3A', foreground='#ECEFF3',
                        padding=(12, 8), borderwidth=0, focusthickness=1,
                        focuscolor='#78BCEA')
        style.map('TButton', background=[('disabled', '#303030'),
                  ('pressed', '#454545'), ('active', '#484848')],
                  foreground=[('disabled', '#757575')])
        style.configure('Accent.TButton', background='#216DA0',
                        font=('Segoe UI', 10, 'bold'), padding=(12, 10))
        style.map('Accent.TButton', background=[('disabled', '#333B40'),
                  ('pressed', '#18547D'), ('active', '#2A83BA')],
                  foreground=[('disabled', '#79848C'), ('!disabled', '#FFFFFF')])
        style.configure('Stop.TButton', foreground='#F2B1B1')
        style.configure('TEntry', fieldbackground='#252525', foreground='#E8EAED',
                        insertcolor='#FFFFFF', padding=8, borderwidth=1)
        style.map('TEntry', fieldbackground=[('disabled', '#303030')],
                  foreground=[('disabled', '#858585')])
        style.configure('Vertical.TScrollbar', background='#555555',
                        troughcolor='#191919', arrowcolor='#AAAAAA', borderwidth=0)
        style.map('Vertical.TScrollbar', background=[('active', '#216DA0')])
        style.configure('Subtitle.TLabel', background='#1D2329', foreground='#E0E5EB',
                        font=('Segoe UI', 18))
        style.configure('ListHead.TLabel', background='#252C32', foreground='#9EAAB5',
                        font=('Segoe UI', 9, 'bold'))
        style.configure('ListTitle.TLabel', background='#252C32', foreground='#F0F3F6',
                        font=('Segoe UI', 10, 'bold'))
        style.configure('ListState.TLabel', background='#252C32', foreground='#AEBAC5',
                        font=('Segoe UI', 9))
        style.configure('Row.TButton', padding=(8, 5), font=('Segoe UI', 9),
                        background='#29323A', borderwidth=1)
        style.configure('TButton', background='#29323A', borderwidth=1)
        style.configure('Accent.TButton', background='#1683E8', borderwidth=2,
                        relief='raised', lightcolor='#65B3F5', darkcolor='#0D5294',
                        bordercolor='#105C9F', anchor='center')
        style.map('Accent.TButton', background=[('disabled', '#333B40'),
                  ('pressed', '#1269BC'), ('active', '#3197F1')],
                  relief=[('disabled', 'flat'), ('pressed', 'sunken'), ('!pressed', 'raised')],
                  lightcolor=[('disabled', '#424242'), ('pressed', '#0D5294'), ('!pressed', '#65B3F5')],
                  darkcolor=[('disabled', '#424242'), ('pressed', '#65B3F5'), ('!pressed', '#0D5294')])
        style.configure('Process.TLabel', background='#252C32', foreground='#E0E6ED',
                        font=('Segoe UI', 10))
        style.configure('Number.TLabel', background='#252C32', foreground='#8293A7',
                        font=('Segoe UI', 9, 'bold'))
        style.configure('Sequence.TFrame', background='#202A35')
        style.configure('Sequence.TLabel', background='#202A35', foreground='#B5C4D5',
                        font=('Segoe UI', 9))
        style.configure('Accent.TButton', padding=(12, 8), background='#227BD1',
                        borderwidth=1, relief='raised', lightcolor='#5299DB',
                        darkcolor='#17528A', bordercolor='#256CB0')
        style.map('Accent.TButton', background=[('disabled', '#303B48'),
                  ('pressed', '#1A5FA5'), ('active', '#318CE3')],
                  lightcolor=[('pressed', '#17528A'), ('!pressed', '#5299DB')],
                  darkcolor=[('pressed', '#5299DB'), ('!pressed', '#17528A')])
        self.option_add('*Text.background', '#191919')
        self.option_add('*Text.foreground', '#D6DAE0')

    def _dibujar(self):
        """Lista compacta de procesos, consola lateral y acciones inferiores."""
        root = ttk.Frame(self, style='App.TFrame', padding=12)
        root.pack(fill='both', expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)
        header = ttk.Frame(root, style='App.TFrame')
        header.grid(row=0, column=0, sticky='ew', pady=(0, 10))
        ttk.Label(header, text='SONDER', style='Header.TLabel').pack(side='left')
        ttk.Label(header, text='│  Recálculo', style='Subtitle.TLabel').pack(side='left', padx=16)
        ttk.Label(header, text='Panel de procesos', style='Sub.TLabel').pack(side='right')

        base = ttk.Frame(root, style='App.TFrame')
        base.grid(row=1, column=0, sticky='ew', pady=(0, 10))
        base.columnconfigure(1, weight=1)
        ttk.Label(base, text='Base de datos (MDB)', style='Sub.TLabel').grid(row=0, column=0, padx=(0, 12))
        self.campo_base = ttk.Entry(base, textvariable=self.ruta)
        self.campo_base.grid(row=0, column=1, sticky='ew')
        self.browse = ttk.Button(base, text='Examinar…', command=self._examinar)
        self.browse.grid(row=0, column=2, padx=(10, 0))
        self.guardar = ttk.Button(base, text='Guardar en INI', command=self._guardar_ruta_ini)
        self.guardar.grid(row=0, column=3, padx=(10, 0))

        content = ttk.Frame(root, style='App.TFrame')
        content.grid(row=2, column=0, sticky='nsew')
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)
        lateral = ttk.Frame(content, style='App.TFrame')
        lateral.grid(row=0, column=0, sticky='ns', padx=(0, 10))
        # Extra height stays below both cards, never between process rows and sequence.
        lateral.rowconfigure(2, weight=1)
        lateral.columnconfigure(0, weight=1)
        lista = tk.Frame(lateral, bg='#252C32', highlightthickness=1,
                         highlightbackground='#344150', bd=0)
        lista.grid(row=0, column=0, sticky='nsew')
        lista.columnconfigure(0, weight=1)
        lista.rowconfigure(0, weight=0)
        filas = ttk.Frame(lista, style='Card.TFrame', padding=(12, 6))
        filas.grid(row=0, column=0, sticky='nsew')
        filas.columnconfigure(1, weight=1)
        ttk.Label(filas, text='Procesos de recálculo', style='ListTitle.TLabel').grid(
            row=0, column=0, columnspan=4, sticky='w', pady=(0, 6))
        ttk.Label(filas, text='PROCESO', style='ListHead.TLabel').grid(
            row=1, column=0, columnspan=2, sticky='w', pady=(0, 6))
        ttk.Label(filas, text='ESTADO', style='ListHead.TLabel').grid(
            row=1, column=2, sticky='w', padx=12, pady=(0, 6))
        for i, (titulo, desc) in NOMBRES.items():
            fila = i * 2 + 1
            tk.Frame(filas, bg='#343F4C', height=1).grid(
                row=fila-1, column=0, columnspan=4, sticky='ew')
            ttk.Label(filas, text=str(i).zfill(2), style='Number.TLabel').grid(
                row=fila, column=0, sticky='w', padx=(0, 10), pady=6)
            ttk.Label(filas, text=titulo, style='Process.TLabel').grid(
                row=fila, column=1, sticky='w', padx=(0, 6), pady=6)
            badge = ttk.Label(filas, text='Pendiente', style='ListState.TLabel',
                              wraplength=95, width=13)
            badge.grid(row=fila, column=2, sticky='w', padx=12, pady=6)
            self.badges[i] = badge
            button = ttk.Button(filas, text='▷ Ejecutar', style='Accent.TButton',
                                command=lambda numero=i: self._comenzar([numero]))
            button.grid(row=fila, column=3, sticky='e', pady=6)
            self.acciones.append(button)
        # Separador entre el botón 4 y la ejecución secuencial
        tk.Frame(filas, bg='#343F4C', height=1).grid(
            row=10,
            column=0,
            columnspan=4,
            sticky='ew',
            pady=(2, 0)
        )
        # Footer in its own non-shrinking grid row: never below a spacer row.
        pie_lista = ttk.Frame(lista, style='Sequence.TFrame', padding=(12, 6))
        pie_lista.grid(row=1, column=0, sticky='ew')
        pie_lista.columnconfigure(0, weight=1)
        ttk.Label(pie_lista, text='Secuencia: 1 → 2 → 3 → 4',
                  style='Sequence.TLabel').grid(row=0, column=0, sticky='w', padx=(0, 10))
        self.todos = ttk.Button(pie_lista, text='Ejecución secuencial',
                               style='Accent.TButton',
                               command=lambda: self._comenzar([1, 2, 3, 4]))
        self.todos.grid(row=0, column=1, sticky='e')
        exportacion = tk.Frame(lateral, bg='#252C32', highlightthickness=1,
                              highlightbackground='#344150', padx=12, pady=6)
        exportacion.grid(row=1, column=0, sticky='ew', pady=(6, 0))
        ttk.Label(exportacion, text='Exportación independiente',
                  style='ListHead.TLabel').pack(anchor='w', pady=(0, 6))
        self.generar_dbi = ttk.Button(exportacion, text='Generar DBI Costos PR',
                                     style='Accent.TButton', command=self._comenzar_dbi)
        self.generar_dbi.pack(fill='x')
        self.estado_dbi = ttk.Label(exportacion, text='Listo', style='ListState.TLabel')
        self.estado_dbi.pack(anchor='w', pady=(6, 0))
        self.acciones.append(self.generar_dbi)

        caja = tk.Frame(content, bg='#252C32', highlightthickness=1,
                        highlightbackground='#344150', bd=0)
        caja.grid(row=0, column=1, sticky='nsew')
        caja.columnconfigure(0, weight=1)
        caja.rowconfigure(1, weight=1)
        console_header = ttk.Frame(caja, style='Card.TFrame', padding=(12, 8))
        console_header.grid(row=0, column=0, columnspan=2, sticky='ew')
        ttk.Label(console_header, text='Salida de ejecución · tiempo real',
                  style='ListTitle.TLabel').pack(side='left')
        ttk.Button(console_header, text='Limpiar', style='Row.TButton',
                   command=self._limpiar).pack(side='right', padx=(8, 0))
        self.salida = tk.Text(caja, state='disabled', wrap='word', width=32, height=12,
                              bg='#161C21', fg='#D6DAE0', insertbackground='white',
                              font=('Consolas', 10), selectbackground='#216DA0',
                              selectforeground='#FFFFFF', relief='flat', borderwidth=0,
                              highlightthickness=0, padx=14, pady=12)
        self.salida.grid(row=1, column=0, sticky='nsew', padx=(1, 0), pady=(0, 1))
        scroll = ttk.Scrollbar(caja, orient='vertical', command=self.salida.yview)
        scroll.grid(row=1, column=1, sticky='ns', pady=(0, 1))
        self.salida.configure(yscrollcommand=scroll.set)
        self.salida.tag_configure('boton', foreground='#78BCEA', font=('Consolas', 10, 'bold'))
        self.salida.tag_configure('etapa', foreground='#BCC3CC', font=('Consolas', 10))
        self.salida.tag_configure('fallo', foreground='#FDA4AF', font=('Consolas', 10, 'bold'))

        tk.Frame(root, bg='#39424B', height=1).grid(row=3, column=0, sticky='ew', pady=(10, 8))
        actions = ttk.Frame(root, style='App.TFrame')
        actions.grid(row=4, column=0, sticky='ew')
        self.cancelar = ttk.Button(actions, text='□  Detener ejecución', style='Stop.TButton',
                                  command=self._detener, state='disabled')
        self.cancelar.pack(side='left')
        self.restaurar = ttk.Button(actions, text='Restaurar respaldo pendiente',
                                    command=self._restaurar_pendiente, state='disabled')
        self.restaurar.pack(side='right')
        self.abrir_logs = ttk.Button(actions, text='Abrir logs', command=self._abrir_logs)
        self.abrir_logs.pack(side='right', padx=12)
        footer = ttk.Frame(root, style='App.TFrame')
        footer.grid(row=5, column=0, sticky='ew', pady=(8, 0))
        ttk.Label(footer, textvariable=self.estado_general, style='Sub.TLabel').pack(side='left')
        ttk.Label(footer, textvariable=self.detalle, style='Sub.TLabel').pack(side='right')

    def _comenzar_dbi(self):
        if self.trabajando:
            return
        if self.recuperacion_pendiente:
            self._avisar('error', 'Recuperación pendiente',
                         'Primero restaurá la MDB del recálculo interrumpido.')
            return
        try:
            opciones = leer_configuracion()
            valor_base = opciones.get('DBI_COSTOS', 'base_access', fallback='').strip()
            base = ruta_desde_ini(valor_base) if valor_base else Path(self.ruta.get()).resolve()
            if not base.is_file():
                raise FileNotFoundError('No existe la base para DBI: {}'.format(base))
            carpeta = opciones.get('DBI_COSTOS', 'carpeta_salida', fallback='').strip()
            salida = ruta_desde_ini(carpeta) if carpeta else base.parent
            nombre = opciones.get('DBI_COSTOS', 'nombre_archivo', fallback='costos_pr.dbi').strip()
            if Path(nombre).name != nombre or not nombre.lower().endswith('.dbi'):
                raise ValueError('nombre_archivo debe ser un nombre .dbi sin carpetas.')
            destino = salida / nombre
            exe = ruta_desde_ini(opciones.get('EJECUTABLES', 'dbi_costos',
                                fallback='Generar_DBI_Costos_PR/Generar_DBI_Costos_PR.exe'))
            if exe.is_file():
                comando = [str(exe)]
            elif getattr(sys, 'frozen', False):
                raise FileNotFoundError('No existe el ejecutable DBI: {}'.format(exe))
            else:
                script = CARPETA / 'armado_dbi_costos.py'
                if not script.is_file():
                    raise FileNotFoundError(str(script))
                comando = [str(elegir_python()), '-u', str(script)]
            comando += ['--base', str(base), '--salida', str(salida), '--nombre', nombre]
        except Exception as exc:
            self._avisar('error', 'No se puede generar DBI', str(exc))
            return
        self.detener.clear()
        self.boton_actual = None
        self._bloquear_controles(True)
        # La exportación publica el DBI al final. Se deja terminar para evitar
        # interrumpir el reemplazo final del archivo de salida.
        self.cancelar.configure(state='disabled')
        self.estado_dbi.configure(text='Generando…')
        self.estado_general.set('Generando DBI Costos PR')
        self.detalle.set(str(destino))
        threading.Thread(target=self._trabajar_dbi, args=(comando, destino), daemon=True).start()

    def _trabajar_dbi(self, comando, destino):
        inicio = time.perf_counter()
        error = ''
        self._escribir_evento('INICIO | Generar DBI Costos PR')
        try:
            entorno = os.environ.copy()
            entorno['PYTHONIOENCODING'] = 'utf-8'
            self.proceso = subprocess.Popen(
                comando, cwd=str(CARPETA), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, universal_newlines=True,
                encoding='utf-8', errors='replace', bufsize=1, env=entorno,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0)
            for linea in self.proceso.stdout:
                if linea.strip():
                    self._emitir(linea.rstrip())
            retorno = self.proceso.wait()
            if retorno != 0:
                raise RuntimeError('El generador devolvió código {}. Revisá la consola.'.format(retorno))
            if not destino.is_file() or destino.stat().st_size == 0:
                raise RuntimeError('El generador terminó sin el archivo DBI esperado.')
            self._escribir_evento('FIN | DBI generado: {}'.format(destino))
        except Exception as exc:
            error = str(exc)
            self._escribir_evento('ERROR | Generar DBI Costos PR | ' + error)
        finally:
            if self.proceso is not None:
                if self.proceso.poll() is None:
                    self.proceso.terminate()
                    try:
                        self.proceso.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        self.proceso.kill()
                        self.proceso.wait()
                if self.proceso.stdout:
                    self.proceso.stdout.close()
            self.proceso = None
            self.eventos.put(('dbi_terminado', error, str(destino), time.perf_counter()-inicio))

    def _examinar(self):
        """Selecciona el archivo de trabajo desde un diálogo sin iniciar cálculo."""
        ruta = filedialog.askopenfilename(title='Seleccionar gesinaN.mdb',
                                          filetypes=[('Access MDB', '*.mdb')])
        if ruta:
            self.ruta.set(ruta)

    def _guardar_ruta_ini(self):
        """Persiste la base seleccionada en configuracion.ini, sin cambiar los EXE."""
        if self.trabajando:
            return
        try:
            base = validar_ruta_base(self.ruta.get())
            opciones = leer_configuracion()
            opciones.set('RUTAS', 'base_access', str(base))
            with ARCHIVO_INI.open('w', encoding='utf-8') as salida:
                opciones.write(salida)
            self.opciones = opciones
            self._escribir('{} | CONFIGURACIÓN | Ruta MDB guardada'.format(marca_tiempo()))
        except Exception as exc:
            messagebox.showerror('No se guardó el INI', str(exc))

    def _sonido_notificacion(self, tipo):
        """Emite un sonido de Windows para exito, error o cancelacion.

        Se llama UNICAMENTE desde el hilo principal de Tkinter. Si Windows
        Server no tiene servicio de audio, el cuadro de dialogo igual se ve.
        """
        try:
            if os.name == 'nt':
                import winsound
                # Usar sonidos del sistema, sin archivos WAV externos.
                sonido = (winsound.MB_ICONASTERISK if tipo == 'exito' else
                          winsound.MB_ICONEXCLAMATION if tipo == 'detenido' else
                          winsound.MB_ICONHAND)
                winsound.MessageBeep(sonido)
                return
            self.bell()
        except (OSError, RuntimeError, tk.TclError):
            # Nunca interrumpir la supervision por falta de salida de audio.
            pass

    def _avisar(self, tipo, titulo, mensaje):
        """Muestra una unica alerta modal y sonido, desde el hilo grafico."""
        self._sonido_notificacion(tipo)
        if tipo == 'exito':
            messagebox.showinfo(titulo, mensaje, parent=self)
        elif tipo == 'detenido':
            messagebox.showwarning(titulo, mensaje, parent=self)
        else:
            messagebox.showerror(titulo, mensaje, parent=self)

    def _notificar_finalizacion(self, resultado, ultimo, botones, duracion, error_supervision):
        """Notifica AL TERMINAR todo el trabajo, incluida la restauracion.

        Ejecutar todos genera UN SOLO aviso al final: no uno por boton.
        Las ejecuciones individuales muestran el boton y su resultado.
        """
        secuencia_completa = len(botones) > 1
        identificacion = ('la secuencia 1 → 2 → 3 → 4' if secuencia_completa else
                          'el Botón {} ({})'.format(botones[0], NOMBRES[botones[0]][0]))
        tiempo = '{} min {:05.2f} s'.format(int(duracion // 60), duracion % 60)
        if resultado == 'EXITOSO':
            self._avisar('exito', 'Recálculo finalizado',
                         'Finalizó correctamente {}.\n\nDuración total: {}.'.format(
                             identificacion, tiempo))
            return

        previo = leer_estado()
        motivo = error_supervision or ''
        restauracion = ''
        if ultimo is not None and previo.get('boton') == ultimo:
            # El estado se escribe DESPUES del rollback, no antes.
            motivo = motivo or str(previo.get('mensaje') or '')
            estado_mdb = previo.get('estado')
            if estado_mdb == 'RESTAURADO':
                restauracion = 'La MDB fue restaurada al estado anterior a este botón.'
            elif estado_mdb == 'RECUPERACION_PENDIENTE':
                restauracion = ('La restauración de la MDB está PENDIENTE. '
                                'No vuelvas a ejecutar hasta recuperar el respaldo.')
        if not restauracion and self.recuperacion_pendiente:
            restauracion = ('La restauración de la MDB está PENDIENTE. '
                            'No vuelvas a ejecutar hasta recuperar el respaldo.')
        if not restauracion:
            restauracion = 'Revisá los logs para comprobar el estado de la MDB.'
        if resultado == 'DETENIDO':
            self._avisar('detenido', 'Recálculo detenido',
                         'Se detuvo {} durante el Botón {}.\n\n{}\n\nDuración: {}.'.format(
                             identificacion, ultimo or '?', restauracion, tiempo))
        else:
            self._avisar('error', 'Error en recálculo',
                         'No pudo completarse {}.\nBotón afectado: {}.\n\n'
                         'Motivo: {}\n\n{}\n\nDuración transcurrida: {}.'.format(
                             identificacion, ultimo or '?', motivo or 'Ver logs del panel',
                             restauracion, tiempo))

    def _abrir_logs(self):
        """Abre la carpeta de trazas y del estado recuperable desde Explorer."""
        if os.name == 'nt':
            os.startfile(str(CARPETA_LOGS))
        else:
            messagebox.showinfo('Carpeta de logs', str(CARPETA_LOGS))

    def _limpiar(self):
        """Borra únicamente la vista de consola, sin tocar los registros del disco."""
        self.salida.configure(state='normal')
        self.salida.delete('1.0', 'end')
        self.salida.configure(state='disabled')

    def _escribir(self, texto):
        """Agrega mensajes a la consola y al registro operativo del panel."""
        self.salida.configure(state='normal')
        # Una línea en blanco separa BOTONES completos. No se utilizan
        # bandas de guiones ni espacios dobles para las etapas internas.
        if '=' * 12 in texto:
            self.salida.insert('end', '\n')
        if '=' * 12 in texto:
            estilo = 'boton'
        elif re.search(r'\bEtapa\s+\d+(?:/\d+)?\s*\|', texto, re.I):
            estilo = 'etapa'
        elif 'ERROR |' in texto or 'DETENIDO |' in texto:
            estilo = 'fallo'
        else:
            estilo = None
        if estilo:
            self.salida.insert('end', texto + '\n', estilo)
        else:
            self.salida.insert('end', texto + '\n')
        self.salida.see('end')
        self.salida.configure(state='disabled')
        try:
            with LOG_PANEL.open('a', encoding='utf-8') as log:
                log.write(texto + '\n')
        except OSError:
            pass

    def _emitir(self, texto):
        """Envía una línea desde el hilo de trabajo hasta el hilo Tkinter."""
        self.eventos.put(('linea', texto))

    def _escribir_evento(self, texto):
        """Genera una entrada propia del panel con día y hora local."""
        self._emitir('{} | {}'.format(marca_tiempo(), texto))

    def _estado_boton(self, numero, estado):
        """Solicita actualizar la tarjeta de un botón sin acceder a Tk desde otro hilo."""
        self.eventos.put(('tarjeta', numero, estado))

    def _bloquear_controles(self, bloqueado):
        """Impide cambios de base y procesos concurrentes durante una ejecución."""
        self.trabajando = bloqueado
        modo = 'disabled' if bloqueado else 'normal'
        for b in self.acciones + [self.todos, self.browse, self.guardar]:
            b.configure(state=modo)
        self.campo_base.configure(state=modo)
        self.cancelar.configure(state='normal' if bloqueado else 'disabled')

    def _restaurar_estado(self):
        """Detecta procesos inconclusos y exige recuperar antes de reejecutar.

        La restauración no se ejecuta a ciegas al abrir porque podría quedar
        otro proceso Windows modificando la MDB tras cerrarse el panel a la fuerza.
        En esas circunstancias se ofrece el botón de restauración supervisada.
        """
        previo = leer_estado()
        estado = previo.get('estado')
        if previo.get('base'):
            self.ruta.set(previo['base'])
        pendiente = ('EN_CURSO', 'INTERRUMPIDO', 'RECUPERACION_PENDIENTE')
        if estado in pendiente and previo.get('respaldo'):
            self.recuperacion_pendiente = previo
            self.restaurar.configure(state='normal')
            boton = previo.get('boton')
            if boton in NOMBRES:
                self.badges[boton].configure(text='Recuperación pendiente')
            self._escribir('{} | RECUPERACIÓN PENDIENTE | Botón {} | {}'.format(
                marca_tiempo(), boton or '?', previo.get('mensaje', 'Ejecución incompleta')))
            self._escribir('{} | Para continuar, verificá que no haya procesos activos y pulsá '
                          '"Restaurar respaldo pendiente".'.format(marca_tiempo()))
            previo['estado'] = 'RECUPERACION_PENDIENTE'
            guardar_estado(previo)
        elif estado in ('ERROR', 'DETENIDO', 'REQUIERE_COMPACTAR', 'RESTAURADO'):
            boton = previo.get('boton')
            if boton in NOMBRES:
                self.badges[boton].configure(text='Restaurado; reejecutar' if estado == 'RESTAURADO'
                                               else 'Reejecutar')
            self._escribir('{} | ÚLTIMA EJECUCIÓN | Botón {} | {}'.format(
                marca_tiempo(), boton or '?', previo.get('mensaje', estado)))
        else:
            self._escribir('{} | Panel listo'.format(marca_tiempo()))

    def _restaurar_pendiente(self):
        """Permite recuperar tras un cierre forzado, sin invocar otro botón."""
        if self.trabajando or not self.recuperacion_pendiente:
            return
        previo = self.recuperacion_pendiente
        if not messagebox.askyesno('Restaurar MDB',
                                   'Se restaurará la MDB previa al Botón {}.\n\n'
                                   'Antes de continuar, cerrá Access y comprobá que no '
                                   'haya otro proceso de recálculo en ejecución.\n\n'
                                   '¿Confirmás la restauración?'.format(previo.get('boton', '?'))):
            return
        try:
            aviso = restaurar_respaldo(previo['base'], previo['respaldo'], previo.get('tamano_previo'))
            guardar_estado({'estado': 'RESTAURADO', 'boton': previo.get('boton'),
                            'base': previo['base'], 'respaldo': '', 'fecha': marca_tiempo(),
                            'mensaje': 'MDB recuperada; se puede reejecutar el botón.'})
            self.recuperacion_pendiente = None
            self.restaurar.configure(state='disabled')
            self._escribir('{} | MDB RESTAURADA | Botón {}'.format(marca_tiempo(), previo.get('boton')))
            if previo.get('boton') in self.badges:
                self.badges[previo['boton']].configure(text='Restaurado; reejecutar')
            if aviso:
                self._escribir('{} | AVISO | {}'.format(marca_tiempo(), aviso))
            messagebox.showinfo('Recuperación completada', 'MDB restaurada al estado previo. '
                                'Podés reejecutar el botón que falló.')
        except Exception as exc:
            messagebox.showerror('Recuperación pendiente', str(exc))
            self._escribir('{} | ERROR DE RECUPERACIÓN | {}'.format(marca_tiempo(), exc))

    def _comenzar(self, botones):
        """Inicia ejecución individual o en secuencia en un hilo no gráfico."""
        if self.trabajando:
            return
        if self.recuperacion_pendiente:
            self._avisar('error', 'Recuperación pendiente',
                         'Primero restaurá la MDB anterior al botón interrumpido.')
            return
        try:
            base = validar_ruta_base(self.ruta.get())
            # Verificar la presencia de los ejecutables ANTES de crear respaldos.
            opciones = leer_configuracion()
            comandos = {i: comando_del_boton(i, base, opciones) for i in botones}
        except Exception as exc:
            self._avisar('error', 'No se puede ejecutar', str(exc))
            return
        self.detener.clear()
        self._bloquear_controles(True)
        self.estado_general.set('En ejecución')
        self.detalle.set('Botones: ' + ' → '.join(str(x) for x in botones))
        threading.Thread(target=self._trabajar, args=(base, comandos, botones), daemon=True).start()

    def _detener(self):
        """Solicita cancelar; el trabajador recuperará la MDB al cerrar el hijo."""
        if not self.trabajando:
            return
        self.detener.set()
        self.estado_general.set('Deteniendo…')
        self._escribir('{} | DETENER SOLICITADO | Botón {}'.format(marca_tiempo(), self.boton_actual or '?'))
        proceso = self.proceso
        if proceso is not None and proceso.poll() is None:
            try:
                proceso.terminate()
            except OSError:
                pass

    def _copia_previa(self, base, boton):
        """Crea un respaldo por botón; impide sobrescribir respaldos anteriores."""
        tam = base.stat().st_size
        libre = shutil.disk_usage(str(base.parent)).free
        # Se requiere espacio para la copia de respaldo y para la copia de
        # trabajo que cada motor crea antes de publicar la MDB procesada.
        if libre < tam * 2 + MARGEN_DISCO:
            raise RuntimeError('Espacio insuficiente para respaldo y copia de trabajo. '
                               'Disponible: {:.2f} GB; necesario: {:.2f} GB.'.format(
                                   libre / 1e9, (tam * 2 + MARGEN_DISCO) / 1e9))
        carpeta = base.parent / 'Respaldos_Recalculo_Panel'
        identificador = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        respaldo = carpeta / '{}_ANTES_B{}_{}.mdb'.format(base.stem, boton, identificador)
        copiar_respaldo_con_cancelacion(base, respaldo, self.detener)
        return respaldo

    def _ejecutar_uno(self, base, comando, numero):
        """Respalda, ejecuta y revierte al estado previo ante error o detención."""
        self.boton_actual = numero
        self._estado_boton(numero, 'En ejecución')
        self._escribir_evento(titulo_evento('INICIO', numero))
        inicio = time.perf_counter()
        respaldo = None
        situacion = 'ERROR'
        mensaje = ''
        tamano_previo = None
        try:
            if self.detener.is_set():
                raise InterrupcionSolicitada('Detenido antes de iniciar el botón.')
            # Validación NUEVA inmediatamente antes del Botón 4, no al inicio
            # de la serie: los primeros 3 botones pueden agrandar la MDB.
            base = validar_ruta_base(base)
            if numero == 4:
                try:
                    tam = comprobar_limite_b4(base)
                    self._escribir_evento('CONTROL INICIAL MDB | {:.3f} GB | inferior al límite de 1,800 GB'.format(tam / 1e9))
                except RuntimeError:
                    situacion = 'REQUIERE_COMPACTAR'
                    raise
            tamano_previo = base.stat().st_size
            if numero == 4:
                modo_rapido = '--escritura' in comando and 'masiva' in comando
                self._escribir_evento('MODO BOTÓN 4 | {}'.format(
                    'Masiva + horno diferencial (adoptado; tolerancia de redondeo 0,001)' if modo_rapido else
                    'SQL estable (invocación manual)'))
            self._escribir_evento('INICIO | Respaldo previo del Botón %d' % numero)
            t_copia = time.perf_counter()
            respaldo = self._copia_previa(base, numero)
            self._escribir_evento('FIN | Respaldo previo del Botón %d | %.2f s' % (
                numero, time.perf_counter()-t_copia))
            guardar_estado({'estado': 'EN_CURSO', 'boton': numero, 'base': str(base),
                            'respaldo': str(respaldo), 'tamano_previo': tamano_previo,
                            'fecha': marca_tiempo(),
                            'mensaje': 'Ejecutando Botón {}'.format(numero)})
            # El comando ya fue validado y puede apuntar a EXE o a Python x86.
            entorno = os.environ.copy()
            entorno['PYTHONIOENCODING'] = 'utf-8'
            # Escribir en fichero del panel no altera los .log de los motores.
            flags = 0
            if os.name == 'nt':
                flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            self.proceso = subprocess.Popen(
                comando, cwd=str(CARPETA), creationflags=flags, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, universal_newlines=True, encoding='utf-8',
                errors='replace', bufsize=1, env=entorno)
            for linea in self.proceso.stdout:
                texto = linea.rstrip('\r\n')
                if not texto.strip():
                    continue
                # El panel ya delimita INICIO/FIN de cada botón con su respaldo.
                # Suprimimos solo el segundo rótulo, emitido por el motor hijo;
                # conservamos las ETAPAS, tareas y mensajes de error completos.
                if '=' * 12 in texto and re.search(r'\bBOT[OÓ]N\s+[1-4]\b', texto, re.I):
                    # El panel ya emitio el encabezado general de este boton.
                    # Se evitan encabezados dobles enviados por el ejecutable.
                    continue
                self._emitir(texto)
            retorno = self.proceso.wait()
            # Se conserva self.proceso hasta finalizar la supervisión.
            if self.detener.is_set():
                raise InterrupcionSolicitada('El usuario detuvo el Botón %d' % numero)
            if retorno != 0:
                raise RuntimeError('El Botón {} devolvió código de error {}.'.format(numero, retorno))
            if not base.is_file() or base.stat().st_size == 0:
                raise RuntimeError('El programa terminó sin una MDB publicada válida.')
            # Persistir el éxito antes de limpiar el respaldo para que un
            # cierre inesperado no confunda la publicación con una falla.
            guardar_estado({'estado': 'PUBLICADO', 'boton': numero, 'base': str(base),
                            'respaldo': str(respaldo), 'tamano_previo': tamano_previo,
                            'fecha': marca_tiempo(), 'mensaje': 'Ejecución exitosa'})
            # Único punto en que el panel elimina el respaldo externo.
            try:
                respaldo.unlink()
                respaldo = None
            except OSError as exc:
                self._escribir_evento('AVISO | No se pudo eliminar respaldo tras éxito: {}'.format(exc))
            situacion = 'EXITOSO'
            self._estado_boton(numero, 'Finalizado')
            self._escribir_evento(titulo_evento('FIN', numero, time.perf_counter()-inicio))
            guardar_estado({'estado': 'EXITOSO', 'boton': numero, 'base': str(base),
                            'respaldo': str(respaldo) if respaldo else '',
                            'fecha': marca_tiempo(), 'mensaje': 'Botón terminado correctamente'})
            return True
        except InterrupcionSolicitada as exc:
            situacion = 'DETENIDO'
            mensaje = str(exc)
        except Exception as exc:
            mensaje = str(exc)
        finally:
            proceso = self.proceso
            hijo_detenido = True
            if proceso is not None:
                if proceso.poll() is None:
                    try:
                        proceso.terminate()
                        proceso.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        try:
                            proceso.kill()
                            proceso.wait(timeout=15)
                        except (subprocess.TimeoutExpired, OSError):
                            pass
                    except OSError:
                        pass
                hijo_detenido = proceso.poll() is not None
                if hijo_detenido:
                    try:
                        if proceso.stdout:
                            proceso.stdout.close()
                    except OSError:
                        pass
            if situacion != 'EXITOSO':
                self._estado_boton(numero, 'Detenido' if situacion == 'DETENIDO' else 'Error')
                self._escribir_evento(titulo_evento(situacion, numero, time.perf_counter()-inicio))
                self._escribir_evento('MOTIVO | Botón {} | {}'.format(numero, mensaje))
                # No se intenta restaurar si aún puede haber un Python escribiendo.
                # En ese escenario el panel marca recuperación pendiente y
                # no permite iniciar otro cálculo sobre la MDB.
                recuperado = False
                if respaldo and hijo_detenido:
                    self._escribir_evento('INICIO | Restauración previa al Botón {}'.format(numero))
                    t_restaurar = time.perf_counter()
                    try:
                        aviso = restaurar_respaldo(base, respaldo, tamano_previo)
                        respaldo = None  # El respaldo es ahora la propia MDB activa.
                        recuperado = True
                        self._estado_boton(numero, 'Restaurado; reejecutar')
                        self._escribir_evento('FIN | Restauración previa al Botón {} | {:.2f} s'.format(
                            numero, time.perf_counter() - t_restaurar))
                        self._escribir_evento('MDB RESTAURADA | Botón {} | Se puede repetir este botón'.format(numero))
                        if aviso:
                            self._escribir_evento('AVISO | {}'.format(aviso))
                    except Exception as exc:
                        mensaje += ' | RESTAURACIÓN FALLIDA: {}'.format(exc)
                        self._escribir_evento('ERROR | Restauración Botón {} | {}'.format(numero, exc))
                elif respaldo and not hijo_detenido:
                    mensaje += ' | El subproceso sigue activo; no se puede restaurar aún.'
                    self._escribir_evento('ERROR | Subproceso activo. Restauración bloqueada.')
                if respaldo:
                    self._escribir_evento('RESPALDO CONSERVADO | {}'.format(respaldo))
                estado_final = ('RESTAURADO' if recuperado else
                                'RECUPERACION_PENDIENTE' if respaldo else situacion)
                datos = {'estado': estado_final, 'boton': numero, 'base': str(base),
                         'respaldo': str(respaldo) if respaldo else '',
                         'tamano_previo': tamano_previo, 'fecha': marca_tiempo(),
                         'mensaje': mensaje}
                guardar_estado(datos)
                if respaldo:
                    self.recuperacion_pendiente = datos
                    self.eventos.put(('pendiente', True))
            self.proceso = None
        return False

    def _trabajar(self, base, comandos, botones):
        """Ejecuta en orden; ante fallo, no inicia botones posteriores."""
        inicio = time.perf_counter()
        resultado = 'EXITOSO'
        ultimo = None
        error_supervision = ''
        try:
            for numero in botones:
                ultimo = numero
                if not self._ejecutar_uno(base, comandos[numero], numero):
                    resultado = 'DETENIDO' if self.detener.is_set() else 'INCOMPLETO'
                    break
            if resultado == 'EXITOSO':
                self._escribir_evento('FIN | Secuencia {} | {:.2f} s'.format(
                    '→'.join(str(n) for n in botones), time.perf_counter()-inicio))
            else:
                self._escribir_evento('SECUENCIA INTERRUMPIDA | Se detuvo en Botón {}. '
                                     'Podés volver a ejecutar ese botón manualmente.'.format(ultimo))
        except Exception as exc:
            resultado = 'ERROR'
            error_supervision = str(exc)
            self._escribir_evento('ERROR | Supervisión de la secuencia | {}'.format(exc))
        finally:
            self.eventos.put(('terminado', resultado, ultimo, tuple(botones),
                              time.perf_counter() - inicio, error_supervision))

    def _leer_eventos(self):
        """Transfiere mensajes del hilo de cálculo al hilo principal de Tkinter."""
        try:
            for _ in range(400):
                try:
                    ev = self.eventos.get_nowait()
                except queue.Empty:
                    break
                if ev[0] == 'linea':
                    self._escribir(ev[1])
                elif ev[0] == 'tarjeta':
                    self.badges[ev[1]].configure(text=ev[2])
                elif ev[0] == 'pendiente':
                    self.restaurar.configure(state='normal')
                elif ev[0] == 'dbi_terminado':
                    _, error, destino, duracion = ev
                    self._bloquear_controles(False)
                    self.estado_dbi.configure(text='Error' if error else 'Generado')
                    self.estado_general.set('Error DBI' if error else 'DBI generado')
                    self.detalle.set('Duración: {:.2f} s'.format(duracion))
                    self._avisar('error' if error else 'exito', 'Generar DBI Costos PR',
                                 error if error else 'Archivo generado:\n' + destino)
                elif ev[0] == 'terminado':
                    _, resultado, ultimo, botones, duracion, error_supervision = ev
                    self._bloquear_controles(False)
                    self.estado_general.set(resultado)
                    self.detalle.set('Último botón: {}'.format(ultimo) if ultimo else 'Listo')
                    self._notificar_finalizacion(resultado, ultimo, botones,
                                                 duracion, error_supervision)
        finally:
            self.after(100, self._leer_eventos)

    def _cerrar(self):
        """Evita cerrar el panel mientras exista un subprocess supervisado."""
        if self.trabajando:
            messagebox.showwarning('Proceso activo',
                                   'Primero usá "Detener ejecución" y esperá el estado final. '
                                   'El respaldo se conservará si la tarea se interrumpe.')
            return
        self.destroy()


def main():
    """Abre el panel; todos los procesos de Access se ejecutan en subprocess x86."""
    app = PanelRecalculo()
    app.mainloop()


if __name__ == '__main__':
    main()
