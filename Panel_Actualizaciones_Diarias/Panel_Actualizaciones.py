# PANEL DE ACTUALIZACIONES DIARIAS - SONDER
# REDISENO VISUAL 2026: interfaz oscura, barra lateral y botones de estilo moderno.
# Conserva las CUATRO acciones operativas previas, su orden, sus argumentos,
# la salida en tiempo real y la lectura de logs. NO modifica las MDB por cuenta propia.
# Nuevo bloque Recepciones: verificacion SOLO LECTURA de actu_rece.TXT.
# La carga definitiva queda deshabilitada hasta recibir el codigo original de:
# gestor.Vacia_Actu_rec, gestor.actua_recep_1 y gestor.ejecutasql (o su contrato exacto).
# Compatible con Python 3.8.10 x86; solo utiliza la biblioteca estandar Tkinter.

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

CARPETA = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
if getattr(sys, 'frozen', False) and CARPETA.name == Path(sys.executable).stem:
    CARPETA = CARPETA.parent

FLUJOS = {
    'Pedidos': {
        'titulo': 'Actualización de Pedidos',
        'descripcion': 'Carga a temporales y aplicación definitiva de pedidos.',
        'etapas': (
            ('Etapa 1 · Importar pedidos', 'Actualizacion_Pedidos'),
            ('Etapa 2 · Aplicar pedidos', 'Actualizacion_Tablas_Pedidos'),
        ),
        'log': 'actualizacion_pedidos.log',
        'color': '#2779DB',
    },
    'General': {
        'titulo': 'Actualización General',
        'descripcion': 'Pedidos, stock, materia prima y producción.',
        'etapas': (
            ('Etapa 1 · Importar datos', 'Actualizacion_General'),
            ('Etapa 2 · Actualizar tablas', 'Actualizacion_Tablas'),
        ),
        'log': 'actualizacion_general.log',
        'color': '#2779DB',
    },
    'Recepciones': {
        'titulo': 'Recepciones de materia prima',
        'descripcion': 'Importación original de actu_rece.TXT (pendiente de completar).',
        'etapas': (
            ('Verificar archivo TXT', 'Verificar_Recepciones'),
        ),
        'log': 'verificacion_recepciones.log',
        'color': '#D6A75A',
    },
}

PALETA = {
    'fondo': '#17191E',
    'sidebar': '#1F232A',
    'card': '#282C34',
    'card2': '#2F343D',
    'borde': '#383E48',
    'texto': '#F3F5F9',
    'muted': '#A6AEBA',
    'accent': '#2478C9',
    'accent_hover': '#368FE3',
    'console': '#121519',
    'console_text': '#D6E1EB',
}


class BotonModerno(tk.Canvas):
    """Boton con esquinas suavizadas dibujado con Tkinter puro.

    No requiere CustomTkinter: reduce dependencias en Windows Server 2008 R2.
    """

    def __init__(self, parent, texto, comando, *, primario=True, alto=36,
                 habilitado=True, tamano=9):
        self._fondo_padre = parent.cget('bg')
        self._primario = primario
        self._texto = texto
        self._comando = comando
        self._habilitado = habilitado
        self._encima = False
        self._alto = alto
        self._tamano = tamano
        super().__init__(parent, height=alto, width=180, bg=self._fondo_padre,
                         highlightthickness=0, bd=0, relief='flat', takefocus=1,
                         cursor='hand2' if habilitado else 'arrow')
        self.bind('<Configure>', lambda _e: self._pintar())
        self.bind('<Enter>', self._entrar)
        self.bind('<Leave>', self._salir)
        self.bind('<Button-1>', self._clic)
        self.bind('<Return>', self._clic)
        self.bind('<space>', self._clic)

    def _entrar(self, _e):
        self._encima = True
        self._pintar()

    def _salir(self, _e):
        self._encima = False
        self._pintar()

    def _clic(self, _e):
        if self._habilitado and self._comando:
            self._comando()

    def set_enabled(self, habilitado):
        self._habilitado = bool(habilitado)
        self.configure(cursor='hand2' if habilitado else 'arrow')
        self._pintar()

    def _pintar(self):
        self.delete('all')
        ancho = max(self.winfo_width(), 40)
        alto = self._alto
        radio = 10
        if not self._habilitado:
            relleno, texto = '#343A44', '#7B8491'
        elif self._primario:
            relleno = PALETA['accent_hover'] if self._encima else PALETA['accent']
            texto = PALETA['texto']
        else:
            relleno = '#3D444E' if self._encima else '#353B45'
            texto = '#ECF0F5'
        puntos = [radio, 1, ancho-radio, 1, ancho-1, 1, ancho-1, radio,
                  ancho-1, alto-radio, ancho-1, alto-1, ancho-radio, alto-1,
                  radio, alto-1, 1, alto-1, 1, alto-radio, 1, radio, 1, 1]
        self.create_polygon(puntos, fill=relleno, outline='', smooth=True, splinesteps=24)
        self.create_text(ancho/2, alto/2, text=self._texto, fill=texto,
                         font=('Segoe UI', self._tamano, 'bold' if self._primario else 'normal'),
                         anchor='center')


class PanelActualizaciones(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Sonder | Actualizaciones diarias')
        self.geometry('1110x725')
        self.minsize(990, 630)
        self.configure(bg=PALETA['fondo'])
        self.eventos: queue.Queue = queue.Queue()
        self.ocupado = False
        self.proceso_actual = None
        self.estado_general = tk.StringVar(value='Listo')
        self.detalle_estado = tk.StringVar(value='Esperando una acción')
        self.tarjetas = {}
        self.botones = {}
        self._configurar_estilos()
        self._dibujar()
        self.after(100, self._leer_eventos)

    def _configurar_estilos(self):
        estilos = ttk.Style(self)
        try:
            estilos.theme_use('clam')
        except tk.TclError:
            pass
        estilos.configure('MutedBadge.TLabel', background='#3A414D',
                          foreground='#B8C2CE', padding=(9, 4), font=('Segoe UI', 8, 'bold'))
        estilos.configure('Badge.TLabel', background='#1C476B',
                          foreground='#EAF5FF', padding=(9, 4), font=('Segoe UI', 8, 'bold'))

    def _texto(self, parent, titulo, *, tamano=10, negrita=False, color=None, bg=None, **kwargs):
        return tk.Label(parent, text=titulo if 'textvariable' not in kwargs else '', bg=bg or parent.cget('bg'),
                        fg=color or PALETA['texto'], font=('Segoe UI', tamano,
                        'bold' if negrita else 'normal'), **kwargs)

    def _dibujar(self):
        # La barra lateral es estetica/informativa; las acciones estan todas en las tarjetas.
        lado = tk.Frame(self, bg=PALETA['sidebar'], width=205)
        lado.pack(side='left', fill='y')
        lado.pack_propagate(False)
        tk.Frame(lado, bg=PALETA['accent'], width=4).pack(side='left', fill='y')
        contenido_lado = tk.Frame(lado, bg=PALETA['sidebar'], padx=17)
        contenido_lado.pack(fill='both', expand=True)
        self._texto(contenido_lado, 'SONDER', tamano=19, negrita=True,
                    bg=PALETA['sidebar']).pack(anchor='w', pady=(27, 0))
        self._texto(contenido_lado, 'SISTEMAS  /  OPERACIONES', tamano=8,
                    color=PALETA['muted'], bg=PALETA['sidebar']).pack(anchor='w', pady=(3, 33))
        self._texto(contenido_lado, 'PROCESOS', tamano=8, negrita=True,
                    color='#7F8B9A', bg=PALETA['sidebar']).pack(anchor='w', pady=(0, 14))
        for nombre in ['  Actualización de pedidos', '  Actualización general',
                       '  Recepciones de materia prima']:
            item = tk.Frame(contenido_lado, bg=PALETA['sidebar'])
            item.pack(fill='x', pady=5)
            self._texto(item, nombre, tamano=9, bg=PALETA['sidebar'],
                        color='#DCE3EC', anchor='w', wraplength=164,
                        justify='left').pack(fill='x')
        tk.Frame(contenido_lado, bg=PALETA['borde'], height=1).pack(fill='x', pady=24)
        self._texto(contenido_lado, 'EJECUCIÓN ACTUAL', tamano=8, negrita=True,
                    color='#7F8B9A', bg=PALETA['sidebar']).pack(anchor='w')
        self._texto(contenido_lado, '', tamano=10, color='#DCE3EC',
                    bg=PALETA['sidebar'], textvariable=self.estado_general,
                    wraplength=170, justify='left').pack(anchor='w', pady=(7, 0))
        tk.Frame(contenido_lado, bg=PALETA['sidebar']).pack(fill='both', expand=True)
        self._texto(contenido_lado, 'Windows Server 2008 R2', tamano=8,
                    color='#86909F', bg=PALETA['sidebar']).pack(anchor='w', pady=(0, 18))

        main = tk.Frame(self, bg=PALETA['fondo'], padx=19, pady=13)
        main.pack(side='left', fill='both', expand=True)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(3, weight=1)

        encabezado = tk.Frame(main, bg=PALETA['fondo'])
        encabezado.grid(row=0, column=0, sticky='ew', pady=(0, 15))
        self._texto(encabezado, 'Actualizaciones diarias', tamano=19,
                    negrita=True).pack(anchor='w')
        self._texto(encabezado, 'Administración de procesos · Access / PRESEA',
                    color=PALETA['muted'], tamano=9).pack(anchor='w', pady=(3, 0))

        cards = tk.Frame(main, bg=PALETA['fondo'])
        cards.grid(row=1, column=0, sticky='ew', pady=(0, 11))
        cards.grid_columnconfigure(0, weight=1, uniform='procesos')
        cards.grid_columnconfigure(1, weight=1, uniform='procesos')
        for col, clave in enumerate(('Pedidos', 'General')):
            self._tarjeta_proceso(cards, clave, col)

        self._tarjeta_recepciones(main)
        self._dibujar_consola(main)
        self._dibujar_statusbar(main)
        self._escribir('Panel iniciado.\n')
        self._escribir('Recepciones de materia prima: verificación disponible; carga definitiva bloqueada hasta completar funciones VB.\n')

    def _base_tarjeta(self, parent, *, fila, columna, padx=0, pady=0):
        exterior = tk.Frame(parent, bg=PALETA['borde'], padx=1, pady=1)
        exterior.grid(row=fila, column=columna, sticky='nsew', padx=padx, pady=pady)
        interior = tk.Frame(exterior, bg=PALETA['card'], padx=13, pady=11)
        interior.pack(fill='both', expand=True)
        return interior

    def _tarjeta_proceso(self, parent, clave, col):
        info = FLUJOS[clave]
        card = self._base_tarjeta(parent, fila=0, columna=col,
                                  padx=(0, 6) if col == 0 else (6, 0))
        cab = tk.Frame(card, bg=PALETA['card'])
        cab.pack(fill='x')
        cab.grid_columnconfigure(0, weight=1)
        self._texto(cab, info['titulo'], tamano=11, negrita=True).grid(row=0, column=0, sticky='w')
        badge = ttk.Label(cab, text='Sin ejecutar', style='MutedBadge.TLabel')
        badge.grid(row=0, column=1, sticky='e', padx=(7, 0))
        self.tarjetas[clave] = {'badge': badge}
        self._texto(card, info['descripcion'], tamano=9, color=PALETA['muted'],
                    wraplength=340, justify='left').pack(anchor='w', pady=(7, 12))
        acciones = tk.Frame(card, bg=PALETA['card'])
        acciones.pack(fill='x')
        acciones.columnconfigure(0, weight=1, uniform='acciones')
        acciones.columnconfigure(1, weight=1, uniform='acciones')
        for i, titulo in enumerate(('1 · Importar', '2 · Aplicar')):
            btn = BotonModerno(acciones, titulo, lambda f=clave, etapa=i: self._ejecutar(f, etapa))
            btn.grid(row=0, column=i, sticky='ew', padx=(0, 5) if i == 0 else (5, 0))
            self.botones[(clave, i)] = btn
        util = tk.Frame(card, bg=PALETA['card'])
        util.pack(fill='x', pady=(8, 0))
        self._enlace(util, 'Abrir log', lambda f=clave: self._abrir_log(f)).pack(side='left', padx=(0, 16))
        self._enlace(util, 'Abrir carpeta', self._abrir_carpeta).pack(side='left')

    def _enlace(self, parent, texto, comando):
        etiqueta = self._texto(parent, texto, tamano=9, color='#7EBAEF', cursor='hand2')
        etiqueta.bind('<Button-1>', lambda _e: comando())
        etiqueta.bind('<Enter>', lambda _e: etiqueta.configure(fg='#ABD7FF'))
        etiqueta.bind('<Leave>', lambda _e: etiqueta.configure(fg='#7EBAEF'))
        return etiqueta

    def _tarjeta_recepciones(self, parent):
        card = self._base_tarjeta(parent, fila=2, columna=0, pady=(0, 10))
        top = tk.Frame(card, bg=PALETA['card'])
        top.pack(fill='x')
        top.columnconfigure(0, weight=1)
        self._texto(top, 'Recepciones de materia prima', tamano=11,
                    negrita=True).grid(row=0, column=0, sticky='w')
        badge = ttk.Label(top, text='Pendiente de integrar', style='MutedBadge.TLabel')
        badge.grid(row=0, column=1, sticky='e')
        self.tarjetas['Recepciones'] = {'badge': badge}
        self._texto(card, 'Carga heredada desde actu_rece.TXT: primero verificar archivo; aplicar requiere funciones VB faltantes.',
                    tamano=9, color=PALETA['muted'], wraplength=730,
                    justify='left').pack(anchor='w', pady=(6, 9))
        fila = tk.Frame(card, bg=PALETA['card'])
        fila.pack(fill='x')
        fila.grid_columnconfigure(0, weight=1)
        fila.grid_columnconfigure(1, weight=1)
        fila.grid_columnconfigure(2, weight=1)
        verificar = BotonModerno(fila, 'Verificar actu_rece.TXT',
                                 lambda: self._ejecutar('Recepciones', 0), alto=35)
        verificar.grid(row=0, column=0, sticky='ew', padx=(0, 8))
        aplicar = BotonModerno(fila, 'Aplicar recepciones (pendiente)',
                               None, habilitado=False, alto=35, primario=False)
        aplicar.grid(row=0, column=1, sticky='ew', padx=(0, 8))
        self.botones[('Recepciones', 0)] = verificar
        tk.Frame(fila, bg=PALETA['card']).grid(row=0, column=2, sticky='ew')
        self._enlace(fila, 'Ver log de verificación', lambda: self._abrir_log('Recepciones')).grid(row=0, column=2, sticky='e')

    def _dibujar_consola(self, parent):
        exterior = self._base_tarjeta(parent, fila=3, columna=0)
        exterior.grid_columnconfigure(0, weight=1)
        exterior.grid_rowconfigure(1, weight=1)
        arriba = tk.Frame(exterior, bg=PALETA['card'])
        arriba.grid(row=0, column=0, sticky='ew', pady=(0, 8))
        self._texto(arriba, 'Consola  ·  salida en tiempo real', negrita=True,
                    tamano=11).pack(side='left')
        self._enlace(arriba, 'Limpiar salida', self._limpiar_salida).pack(side='right')
        self.salida = scrolledtext.ScrolledText(
            exterior, height=9, font=('Consolas', 10), bg=PALETA['console'],
            fg=PALETA['console_text'], insertbackground=PALETA['texto'],
            selectbackground='#315274', relief='flat', wrap='word',
            padx=13, pady=11, state='disabled', highlightthickness=0,
        )
        self.salida.grid(row=1, column=0, sticky='nsew')

    def _dibujar_statusbar(self, parent):
        barra = tk.Frame(parent, bg=PALETA['fondo'])
        barra.grid(row=4, column=0, sticky='ew', pady=(9, 1))
        self._texto(barra, '●', color='#69B8E8', negrita=True,
                    tamano=11).pack(side='left', padx=(0, 8))
        self._texto(barra, '', color='#C7D0DA', tamano=9,
                    textvariable=self.estado_general).pack(side='left')
        self._texto(barra, '', color=PALETA['muted'], tamano=9,
                    textvariable=self.detalle_estado).pack(side='right')

    def _set_badge(self, flujo: str, texto: str, estilo='MutedBadge.TLabel'):
        tarjeta = self.tarjetas.get(flujo)
        if tarjeta:
            tarjeta['badge'].configure(text=texto, style=estilo)

    def _actualizar_estado_botones(self):
        # Mantiene el bloqueo de TODAS las acciones cuando ya existe una tarea activa.
        for boton in self.botones.values():
            boton.set_enabled(not self.ocupado)
        # El boton "Aplicar recepciones" no está en self.botones: queda siempre deshabilitado.

    def _escribir(self, texto: str):
        self.salida.configure(state='normal')
        self.salida.insert('end', texto)
        self.salida.see('end')
        self.salida.configure(state='disabled')

    def _limpiar_salida(self):
        self.salida.configure(state='normal')
        self.salida.delete('1.0', 'end')
        self.salida.configure(state='disabled')

    def _comando(self, nombre: str, aplicar: bool):
        # Busca el ejecutable .exe en la carpeta del panel; si no existe y el
        # panel se ejecuta como .py, admite ejecutar el script con Python -u.
        # -u permite mostrar los print() en tiempo real, sin búfer.
        exe = CARPETA / f'{nombre}.exe'
        # [COMPATIBILIDAD ONEDIR] Cada proceso tiene su propia subcarpeta.
        exe_onedir = CARPETA / nombre / f'{nombre}.exe'
        py = CARPETA / f'{nombre}.py'
        if exe_onedir.is_file():
            cmd = [str(exe_onedir)]
        elif exe.is_file():
            cmd = [str(exe)]
        elif py.is_file() and not getattr(sys, 'frozen', False):
            cmd = [sys.executable, '-u', str(py)]
        else:
            raise FileNotFoundError(f'No encontré {nombre}.exe en {CARPETA}. En modo Python también se admite {nombre}.py.')
        # Equivalencia con el proceso heredado: la segunda etapa aplica las
        # actualizaciones definitivas; sin --confirmar haría ROLLBACK/prueba.
        # Se mantiene este argumento aunque se elimine la ventana de confirmación.
        if aplicar:
            cmd.append('--confirmar')
        return cmd

    def _ejecutar(self, flujo: str, indice: int):
        # Controlador de los botones. NO pide confirmación: localiza el archivo,
        # prepara la salida, bloquea las demás acciones y lanza el trabajador.
        # indice=0: importación (etapa 1). indice=1: actualización definitiva.
        # Protección contra un doble clic mientras ya hay un proceso activo.
        if self.ocupado:
            return
        info = FLUJOS[flujo]
        _, nombre = info['etapas'][indice]
        aplicar = indice == 1 and flujo != 'Recepciones'
        etiqueta = 'Verificación' if flujo == 'Recepciones' else f'Etapa {indice + 1}'

        # Se verifica que exista el .exe o .py solicitado antes de iniciar.
        # Si falta el archivo, se informa el error, pero no hay confirmaciones.
        try:
            comando = self._comando(nombre, aplicar)
        except Exception as error:
            messagebox.showerror('Falta un archivo', str(error))
            return

        # Se marca la etapa como activa y se actualizan los indicadores visuales.
        self.ocupado = True
        self.proceso_actual = (flujo, indice)
        self._actualizar_estado_botones()
        self.estado_general.set('Ejecutando proceso...')
        self.detalle_estado.set(f'{info["titulo"]} · {etiqueta}')
        self._set_badge(flujo, f'{etiqueta} en ejecución', 'Badge.TLabel')
        self._escribir('\n' + '=' * 86 + '\n')
        self._escribir(f'{info["titulo"].upper()} · {etiqueta.upper()}\n')
        self._escribir(f'Programa: {nombre}\n')
        self._escribir(f'Modo: {"VERIFICAR (SIN CAMBIOS EN ACCESS)" if flujo == "Recepciones" else ("CONFIRMAR" if aplicar else "IMPORTAR")}\n')
        self._escribir('=' * 86 + '\n')

        # La actualización corre en un hilo auxiliar; Tkinter sigue respondiendo.
        threading.Thread(target=self._trabajador, args=(comando, flujo, indice), daemon=True).start()

    def _trabajador(self, comando, flujo, indice):
        """Ejecución en segundo plano sin bloquear Tkinter.

        .py: stdout sin búfer, visible línea por línea.
        .exe: seguimiento del log, porque los ejecutables empaquetados
              pueden almacenar stdout hasta que finaliza el proceso.
        """
        try:
            startup = None
            if os.name == 'nt':
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            # Solicita salida Python sin búfer, si el proceso hijo la respeta.
            env = os.environ.copy()
            env['PYTHONUNBUFFERED'] = '1'
            es_exe = Path(comando[0]).suffix.lower() == '.exe'
            ruta_log = CARPETA / FLUJOS[flujo]['log']
            posicion = ruta_log.stat().st_size if es_exe and ruta_log.exists() else 0

            # Inicia un proceso independiente con salida capturada.
            # stdin=DEVNULL evita que se detenga esperando respuestas por teclado.
            proceso = subprocess.Popen(
                comando,
                cwd=str(CARPETA),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                env=env,
                startupinfo=startup,
            )

            # Para .py leemos stdout conforme se generan las líneas;
            # para .exe seguimos el archivo log, que suele actualizarse antes.
            if not es_exe:
                # -u permite ver los print() mientras se ejecuta el script.
                for linea in proceso.stdout:
                    self.eventos.put(('texto', linea))
                codigo = proceso.wait()
            else:
                # En .exe el log sirve como canal fiable de progreso.
                # Consumir stdout en paralelo impide que el pipe se llene.
                stdout_final = deque(maxlen=300)

                def leer_stdout():
                    for linea in proceso.stdout:
                        stdout_final.append(linea)

                lector = threading.Thread(target=leer_stdout, daemon=True)
                lector.start()

                pendiente = b''
                mensajes_log = 0
                while proceso.poll() is None:
                    posicion, pendiente, nuevos = self._seguir_log(ruta_log, posicion, pendiente)
                    mensajes_log += nuevos
                    time.sleep(0.12)

                # Consumir el cierre del log después de que termina el proceso.
                posicion, pendiente, nuevos = self._seguir_log(ruta_log, posicion, pendiente)
                mensajes_log += nuevos
                if pendiente:
                    self.eventos.put(('texto', pendiente.decode('utf-8', errors='replace') + '\n'))
                    mensajes_log += 1

                codigo = proceso.wait()
                lector.join(timeout=2)
                if mensajes_log == 0:
                    # Si el programa no generó log, mostrar su salida capturada.
                    for linea in stdout_final:
                        self.eventos.put(('texto', linea))
                elif codigo != 0 and stdout_final:
                    # Ante un error también mostrar detalles emitidos por stdout.
                    self.eventos.put(('texto', '\n--- Detalles del proceso ---\n'))
                    for linea in stdout_final:
                        self.eventos.put(('texto', linea))

            self.eventos.put(('fin', (flujo, indice, codigo)))
        except Exception as error:
            self.eventos.put(('error', str(error)))

    def _seguir_log(self, ruta, posicion, pendiente):
        """Leer solo las líneas nuevas del archivo log y devolver el offset.

        Admite logs acumulativos y archivos que se reinician durante la tarea.
        No muestra una línea incompleta hasta que se escribe el salto de línea.
        """
        try:
            tamano = ruta.stat().st_size
        except FileNotFoundError:
            return posicion, pendiente, 0
        if tamano < posicion:
            posicion, pendiente = 0, b''
        if tamano == posicion:
            return posicion, pendiente, 0

        with ruta.open('rb') as archivo:
            archivo.seek(posicion)
            nuevo = archivo.read()
        posicion += len(nuevo)
        partes = (pendiente + nuevo).split(b'\n')
        pendiente = partes.pop()
        for linea in partes:
            self.eventos.put(('texto', linea.decode('utf-8', errors='replace') + '\n'))
        return posicion, pendiente, len(partes)

    def _leer_eventos(self):
        # Vacía la cola de mensajes y actualiza la ventana en el hilo principal.
        # También libera los botones al terminar y muestra errores si ocurren.
        try:
            while True:
                tipo, valor = self.eventos.get_nowait()
                if tipo == 'texto':
                    self._escribir(valor)
                    if ' | INICIO | ' in valor:
                        self.detalle_estado.set(valor.split(' | INICIO | ', 1)[1].strip()[:70])
                    elif ' | INICIO MODULO | ' in valor:
                        self.detalle_estado.set('Módulo: ' + valor.split(' | INICIO MODULO | ', 1)[1].strip()[:62])
                elif tipo == 'fin':
                    # Código de salida 0 = ejecución finalizada correctamente.
                    # La ausencia de confirmación NO altera el control de errores.
                    flujo, indice, codigo = valor
                    ok = codigo == 0
                    self.ocupado = False
                    self._actualizar_estado_botones()
                    titulo = FLUJOS[flujo]['titulo']
                    self.estado_general.set('Finalizado correctamente' if ok else f'Finalizó con error (código {codigo})')
                    self.detalle_estado.set(f'{titulo} · {"Verificación" if flujo == "Recepciones" else f"Etapa {indice + 1}"}')
                    self._set_badge(flujo, ('Archivo verificado' if ok else 'Error de validación') if flujo == 'Recepciones' else ('Última ejecución: OK' if ok else 'Última ejecución: ERROR'), 'Badge.TLabel' if ok else 'MutedBadge.TLabel')
                    self._escribir(f'\nFIN {"VERIFICACIÓN" if flujo == "Recepciones" else f"ETAPA {indice + 1}"}: {"OK" if ok else "ERROR"} (código {codigo})\n')
                    if not ok:
                        messagebox.showerror('El proceso falló', f'{titulo}, {"verificación" if flujo == "Recepciones" else f"etapa {indice + 1}"}.\n\nRevisá la salida en pantalla y el log del proceso.')
                elif tipo == 'error':
                    self.ocupado = False
                    self._actualizar_estado_botones()
                    self.estado_general.set('Error al iniciar')
                    self.detalle_estado.set('No se pudo lanzar el proceso')
                    self._escribir(f'ERROR: {valor}\n')
                    messagebox.showerror('Error al iniciar', valor)
        except queue.Empty:
            pass
        self.after(100, self._leer_eventos)

    def _abrir_log(self, flujo: str):
        # Abre el log asociado a Pedidos o General con la aplicación de Windows.
        archivo = CARPETA / FLUJOS[flujo]['log']
        if not archivo.exists():
            messagebox.showinfo('Log no disponible', f'Todavía no existe:\n{archivo}')
            return
        try:
            os.startfile(str(archivo))
        except (OSError, AttributeError) as error:
            messagebox.showerror('No se pudo abrir el log', str(error))

    def _abrir_carpeta(self):
        # Abre la carpeta desde la que se ejecuta el panel.
        try:
            os.startfile(str(CARPETA))
        except (OSError, AttributeError) as error:
            messagebox.showerror('No se pudo abrir la carpeta', str(error))


# Punto de entrada del programa: crea la ventana y espera acciones del usuario.
if __name__ == '__main__':
    PanelActualizaciones().mainloop()
