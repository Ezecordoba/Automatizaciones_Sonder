# -*- coding: utf-8 -*-
"""Selector de hojas (productos) con estética CustomTkinter.

Se mantiene el contrato con Panel_Importador.py:
    VentanaSeleccionHojas(master, archivos, carpeta_origen, al_aceptar,
                         seleccion_anterior=None)

La ventana solo enumera las hojas en un hilo de lectura. No valida estructuras,
no conecta con la base de datos y no escribe en los libros de Excel/ODS.
"""

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from gestion_hojas import catalogar
from tema_oscuro import FONDO, TEXTO, SUAVE, AZUL, VERDE


# Colores compartidos visualmente con el panel principal compactado.
TARJETA = '#202737'
TARJETA_INTERNA = '#273143'
LISTA = '#19212F'
BORDE = '#35445C'
AZUL_PRINCIPAL = '#347EF4'
AZUL_HOVER = '#2265D5'
TEXTO_SECUNDARIO = '#AAB7CC'
BLANCO = '#FFFFFF'


class CasillaCompacta(tk.Canvas):
    """Casilla de 16 px cuyo tilde se dibuja centrado en el recuadro.

    Se conecta a una IntVar normal, de modo que los controles de selección
    y el filtrado siguen utilizando exactamente el mismo estado que antes.
    """

    TAMANO = 16

    def __init__(self, master, variable, command, habilitada=True,
                 fondo=LISTA):
        self.variable = variable
        self.command = command
        self.habilitada = habilitada
        super().__init__(
            master, width=self.TAMANO, height=self.TAMANO,
            bg=fondo, highlightthickness=0, bd=0,
            cursor='hand2' if habilitada else 'arrow',
        )
        self.variable.trace_add('write', self._redibujar)
        self.bind('<Button-1>', self._pulsar)
        self._redibujar()

    def _redibujar(self, *_):
        """Centra el tilde por coordenadas, sin depender de la fuente."""
        self.delete('all')
        marcado = bool(self.variable.get())
        borde = '#8197B9' if self.habilitada else '#58667A'
        relleno = AZUL_PRINCIPAL if marcado and self.habilitada else (
            '#344257' if marcado else LISTA
        )
        # Polígono de esquinas suavemente recortadas, de 16 x 16 px.
        self.create_polygon(
            4, 1, 12, 1, 15, 4, 15, 12,
            12, 15, 4, 15, 1, 12, 1, 4,
            fill=relleno,
            outline=AZUL_PRINCIPAL if marcado and self.habilitada else borde,
            width=1,
        )
        if marcado:
            # Centro geométrico del trazo: aprox. (8, 8).
            self.create_line(
                3.9, 8.1, 6.8, 10.8, 12.2, 5.3,
                fill=BLANCO if self.habilitada else '#A0AFC6',
                width=2.2, capstyle=tk.ROUND, joinstyle=tk.ROUND,
            )

    def _pulsar(self, _evento):
        if not self.habilitada:
            return
        self.variable.set(0 if self.variable.get() else 1)
        if self.command:
            self.command()

    def alternar(self):
        """Permite marcar o desmarcar también haciendo clic en el texto."""
        self._pulsar(None)


class VentanaSeleccionHojas(ctk.CTkToplevel):
    """Elige hojas de varios libros manteniendo sus estados entre filtros.

    Cada hoja se identifica por (ruta absoluta, nombre de la hoja); las hojas
    registradas como procesadas se muestran, pero no pueden seleccionarse.
    """

    def __init__(self, master, archivos, carpeta_origen, al_aceptar,
                 seleccion_anterior=None):
        ctk.set_appearance_mode('dark')
        super().__init__(master, fg_color=FONDO)
        self.title('SONDER | Seleccionar hojas')

        ancho = min(1000, max(850, self.winfo_screenwidth() - 110))
        alto = min(675, max(535, self.winfo_screenheight() - 120))
        self.geometry('{}x{}'.format(ancho, alto))
        self.minsize(830, 525)
        self.transient(master)

        self.archivos = [str(Path(a).resolve()) for a in archivos]
        self.carpeta_origen = carpeta_origen
        self.al_aceptar = al_aceptar
        self.seleccion_anterior = seleccion_anterior

        self.catalogo = []
        self.seleccionadas = set()
        self.procesadas = set()
        self.visibles = set()
        self.expandidos = {}
        self.archivo_activo = None  # Fila resaltada del árbol visual.
        self.variables_hojas = {}
        self.variables_archivos = {}
        self.etiquetas_archivos = {}
        self.cola = queue.Queue()

        self.buscar = tk.StringVar(master=self)
        self.estado = tk.StringVar(master=self, value='Leyendo los nombres de las hojas...')

        self._armar()
        self.buscar.trace_add('write', lambda *_: self._dibujar())
        self.after(60, self._iniciar_lectura)
        self.grab_set()
        self.protocol('WM_DELETE_WINDOW', self.destroy)

    # ------------------------------------------------------------------
    # Diseño de la ventana
    # ------------------------------------------------------------------

    def _armar(self):
        """Crea la cabecera, búsqueda, lista con desplazamiento y resumen."""
        base = ctk.CTkFrame(self, fg_color='transparent')
        base.pack(fill=tk.BOTH, expand=True, padx=20, pady=(16, 16))

        # Cabecera simplificada, en sintonía con el panel principal.
        ctk.CTkLabel(
            base, text='Seleccionar hojas', font=('Segoe UI Semibold', 24),
            text_color=TEXTO, anchor='w', height=34,
        ).pack(fill=tk.X)
        ctk.CTkLabel(
            base, text='Elegí los productos que querés incluir en la simulación.',
            font=('Segoe UI', 11), text_color=TEXTO_SECUNDARIO,
            anchor='w', height=22,
        ).pack(fill=tk.X, pady=(0, 13))

        # Buscar y marcar solamente hojas que coincidan con el filtro vigente.
        barra = ctk.CTkFrame(base, fg_color='transparent')
        barra.pack(fill=tk.X, pady=(0, 12))
        self.entrada_busqueda = ctk.CTkEntry(
            barra, textvariable=self.buscar,
            placeholder_text='Buscar archivo u hoja (producto)...',
            height=37, corner_radius=10, fg_color=LISTA,
            border_color=BORDE, border_width=1,
            font=('Segoe UI', 11), text_color=TEXTO,
            placeholder_text_color='#879AB6',
        )
        self.entrada_busqueda.pack(side=tk.LEFT, fill=tk.X, expand=True,
                                  padx=(0, 10))
        self.boton_todas = ctk.CTkButton(
            barra, text='Seleccionar visibles', width=151, height=37,
            corner_radius=10, fg_color=TARJETA_INTERNA, border_width=1,
            border_color=BORDE, hover_color='#344662',
            font=('Segoe UI', 11), text_color=TEXTO, state='disabled',
            command=lambda: self._marcar_visibles(True),
        )
        self.boton_todas.pack(side=tk.LEFT, padx=(0, 8))
        self.boton_ninguna = ctk.CTkButton(
            barra, text='Quitar selección', width=136, height=37,
            corner_radius=10, fg_color=TARJETA_INTERNA, border_width=1,
            border_color=BORDE, hover_color='#344662',
            font=('Segoe UI', 11), text_color=TEXTO, state='disabled',
            command=lambda: self._marcar_visibles(False),
        )
        self.boton_ninguna.pack(side=tk.LEFT)

        # Zona central: libros/hojas a la izquierda y resumen a la derecha.
        cuerpo = ctk.CTkFrame(base, fg_color='transparent')
        cuerpo.pack(fill=tk.BOTH, expand=True)
        cuerpo.grid_columnconfigure(0, weight=1)
        cuerpo.grid_columnconfigure(1, weight=0, minsize=251)
        cuerpo.grid_rowconfigure(0, weight=1)

        listado = ctk.CTkFrame(
            cuerpo, fg_color=TARJETA, corner_radius=15,
            border_width=1, border_color=BORDE,
        )
        listado.grid(row=0, column=0, sticky='nsew', padx=(0, 12))

        ctk.CTkLabel(
            listado, text='ARCHIVOS Y HOJAS',
            font=('Segoe UI Semibold', 10), text_color='#91A8C8',
            anchor='w', height=20,
        ).pack(fill=tk.X, padx=14, pady=(11, 7))

        self.lista = ctk.CTkScrollableFrame(
            listado, fg_color=LISTA, corner_radius=10,
            scrollbar_button_color='#485B76',
            scrollbar_button_hover_color='#6681AA',
            border_width=0,
        )
        self.lista.pack(fill=tk.BOTH, expand=True, padx=9, pady=(0, 9))

        self._mensaje_lista = ctk.CTkLabel(
            self.lista, text='Leyendo las hojas de los archivos...',
            text_color=SUAVE, font=('Segoe UI', 12),
        )
        self._mensaje_lista.pack(pady=20)

        resumen = ctk.CTkFrame(
            cuerpo, width=251, height=184, fg_color=TARJETA, corner_radius=15,
            border_width=1, border_color=BORDE,
        )
        resumen.grid(row=0, column=1, sticky='new')
        resumen.grid_propagate(False)

        # Título centrado; el bloque de cifras también queda centrado dentro
        # del espacio disponible, sin apoyar el último renglón en el borde.
        ctk.CTkLabel(
            resumen, text='RESUMEN', font=('Segoe UI Semibold', 10),
            text_color='#91A8C8', anchor='center', height=20,
        ).pack(fill=tk.X, pady=(12, 0))

        zona_datos = ctk.CTkFrame(resumen, fg_color='transparent')
        zona_datos.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 9))
        datos = ctk.CTkFrame(
            zona_datos, width=225, height=114, fg_color='transparent',
        )
        datos.pack_propagate(False)
        datos.place(relx=0.5, rely=0.5, anchor='center')

        self.numero_hojas = ctk.CTkLabel(
            datos, text='—', font=('Segoe UI Semibold', 34),
            text_color=TEXTO, anchor='center', height=44,
        )
        self.numero_hojas.pack(fill=tk.X)
        self.texto_hojas = ctk.CTkLabel(
            datos, text='hojas seleccionadas',
            font=('Segoe UI Semibold', 12), text_color=TEXTO,
            anchor='center', height=22,
        )
        self.texto_hojas.pack(fill=tk.X)
        self.texto_pendientes = ctk.CTkLabel(
            datos, text='Preparando archivos...',
            font=('Segoe UI', 11), text_color=TEXTO_SECUNDARIO,
            anchor='center', height=20,
        )
        self.texto_pendientes.pack(fill=tk.X)
        self.texto_archivos = ctk.CTkLabel(
            datos, text='— archivos', font=('Segoe UI', 11),
            text_color=VERDE, anchor='center', height=20,
        )
        self.texto_archivos.pack(fill=tk.X)

        # Pie sin tarjeta extra: estado a la izquierda, confirmación a la derecha.
        pie = ctk.CTkFrame(base, fg_color='transparent')
        pie.pack(fill=tk.X, pady=(12, 0))
        ctk.CTkLabel(
            pie, textvariable=self.estado,
            font=('Segoe UI', 10), text_color=TEXTO_SECUNDARIO,
            anchor='w', wraplength=470, justify=tk.LEFT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        self.boton_aceptar = ctk.CTkButton(
            pie, text='Usar hojas seleccionadas', width=200, height=39,
            corner_radius=10, fg_color=AZUL_PRINCIPAL,
            hover_color=AZUL_HOVER, text_color=BLANCO,
            font=('Segoe UI Semibold', 11), state='disabled',
            command=self._aceptar,
        )
        self.boton_aceptar.pack(side=tk.RIGHT)
        ctk.CTkButton(
            pie, text='Cancelar', width=97, height=39,
            corner_radius=10, fg_color=TARJETA_INTERNA, border_width=1,
            border_color=BORDE, hover_color='#344662',
            font=('Segoe UI', 11), text_color=TEXTO,
            command=self.destroy,
        ).pack(side=tk.RIGHT, padx=(0, 9))

    # ------------------------------------------------------------------
    # Descubrimiento de hojas (sin consultar la base de datos)
    # ------------------------------------------------------------------

    def _iniciar_lectura(self):
        def tarea():
            try:
                resultado = catalogar(self.archivos, self.carpeta_origen)
                self.cola.put(('ok', resultado))
            except Exception as exc:
                self.cola.put(('error', str(exc)))

        threading.Thread(target=tarea, daemon=True).start()
        self.after(100, self._revisar_lectura)

    def _revisar_lectura(self):
        if not self.winfo_exists():
            return
        try:
            accion, resultado = self.cola.get_nowait()
        except queue.Empty:
            self.after(100, self._revisar_lectura)
            return

        if accion == 'error':
            self.estado.set('No se pudieron leer los nombres de las hojas.')
            self._mostrar_mensaje('No se pudieron leer las hojas.')
            messagebox.showerror('Archivos y hojas', resultado, parent=self)
            return

        self.catalogo = resultado
        self.procesadas = {
            (f['ruta'], hoja)
            for f in resultado for hoja in f['procesadas']
        }
        if self.seleccion_anterior is None:
            self.seleccionadas = {
                (f['ruta'], hoja)
                for f in resultado for hoja in f['hojas']
                if (f['ruta'], hoja) not in self.procesadas
            }
        else:
            anterior = {
                (str(Path(ruta).resolve()), hoja)
                for ruta, hojas in self.seleccion_anterior.items()
                for hoja in hojas
            }
            posibles = {
                (f['ruta'], hoja)
                for f in resultado for hoja in f['hojas']
            }
            self.seleccionadas = (anterior & posibles) - self.procesadas

        self.expandidos = {f['ruta']: True for f in resultado}
        self.archivo_activo = resultado[0]['ruta'] if resultado else None
        self.boton_todas.configure(state='normal')
        self.boton_ninguna.configure(state='normal')
        self.estado.set('Elegí las hojas y confirmá. Todavía no se modifica la base de datos.')
        self._dibujar()

    # ------------------------------------------------------------------
    # Filtrado y controles de selección
    # ------------------------------------------------------------------

    def _limpiar_lista(self):
        for widget in self.lista.winfo_children():
            widget.destroy()
        self.variables_hojas.clear()
        self.variables_archivos.clear()
        self.etiquetas_archivos.clear()
        self.visibles.clear()

    def _mostrar_mensaje(self, texto):
        self._limpiar_lista()
        ctk.CTkLabel(
            self.lista, text=texto, font=('Segoe UI', 11),
            text_color=TEXTO_SECUNDARIO,
        ).pack(anchor='center', pady=25)

    def _dibujar(self):
        """Reconstruye únicamente las filas visibles por el filtro de búsqueda."""
        if not self.catalogo or not self.winfo_exists():
            return
        self._limpiar_lista()
        filtro = self.buscar.get().strip().casefold()
        mostrados = 0

        for archivo in self.catalogo:
            ruta = archivo['ruta']
            coincide_archivo = filtro in archivo['nombre'].casefold()
            hojas = [
                hoja for hoja in archivo['hojas']
                if coincide_archivo or filtro in hoja.casefold()
            ]
            if not hojas:
                continue
            mostrados += 1
            self.visibles.update((ruta, hoja) for hoja in hojas)
            self._dibujar_archivo(archivo, hojas)

        if not mostrados:
            ctk.CTkLabel(
                self.lista, text='No se encontraron archivos ni hojas con ese nombre.',
                font=('Segoe UI', 11), text_color=TEXTO_SECUNDARIO,
                wraplength=400,
            ).pack(anchor='center', pady=30)

        self._actualizar_resumen()

    def _dibujar_archivo(self, archivo, hojas):
        """Dibuja un árbol de filas continuo, sin tarjetas por archivo.

        La casilla del archivo sigue actuando sobre sus hojas pendientes, y
        cada hoja mantiene su identificador (ruta absoluta, nombre). Los
        conectores son decorativos: no participan en la selección ni el filtro.
        """
        ruta = archivo['ruta']
        disponibles = [h for h in archivo['hojas']
                       if (ruta, h) not in self.procesadas]
        elegidas = sum((ruta, h) in self.seleccionadas for h in disponibles)
        todas = bool(disponibles) and elegidas == len(disponibles)
        expandido = self.expandidos.get(ruta, True)

        # Un solo fondo para todo el árbol; sin contenedores delimitados por
        # archivos. Solo se resalta ligeramente la fila activa.
        grupo = ctk.CTkFrame(self.lista, fg_color='transparent')
        grupo.pack(fill=tk.X, padx=(5, 7), pady=(1, 2))

        color_fila = '#263E61' if ruta == self.archivo_activo else 'transparent'
        fila_archivo = ctk.CTkFrame(
            grupo, fg_color=color_fila, corner_radius=6, height=34,
        )
        fila_archivo.pack(fill=tk.X)
        fila_archivo.pack_propagate(False)

        ctk.CTkButton(
            fila_archivo, text='▾' if expandido else '▸',
            width=27, height=28, corner_radius=5,
            fg_color='transparent', hover_color='#354966',
            font=('Segoe UI', 16), text_color='#D0DDF0',
            command=lambda r=ruta: self._expandir(r),
        ).pack(side=tk.LEFT, padx=(2, 3))

        variable = tk.IntVar(master=self, value=int(todas))
        self.variables_archivos[ruta] = variable
        CasillaCompacta(
            fila_archivo, variable=variable,
            habilitada=bool(disponibles),
            fondo=color_fila if ruta == self.archivo_activo else LISTA,
            command=lambda r=ruta: self._alternar_archivo(r),
        ).pack(side=tk.LEFT, padx=(0, 7))

        # Ícono de Excel compacto de dos capas, dibujado sin imágenes externas.
        # Se diferencia la hoja cuadriculada del recuadro frontal con la X.
        # Fondo opaco para evitar el uso de "transparent" en tk.Canvas.
        fondo_icono = '#263E61' if ruta == self.archivo_activo else LISTA
        icono_excel = tk.Canvas(
            fila_archivo, width=21, height=20,
            bg=fondo_icono, highlightthickness=0, bd=0,
        )
        icono_excel.pack(side=tk.LEFT, padx=(0, 9))

        # Hoja posterior: da al ícono el aspecto reconocible de Excel.
        icono_excel.create_rectangle(
            6, 1, 20, 19, fill='#107C41', outline='',
        )
        icono_excel.create_line(13, 3, 13, 18, fill='#49AC77', width=1)
        icono_excel.create_line(7, 9, 19, 9, fill='#49AC77', width=1)
        icono_excel.create_line(7, 14, 19, 14, fill='#49AC77', width=1)

        # Placa verde frontal, más pequeña, con la X centrada.
        icono_excel.create_rectangle(
            0, 3, 14, 18, fill='#168C50', outline='',
        )
        icono_excel.create_text(
            7, 10.5, text='X', fill=BLANCO,
            font=('Segoe UI Semibold', 9), anchor='center',
        )

        cantidad = len(archivo['hojas'])
        descripcion = '{} ({} {})'.format(
            archivo['nombre'], cantidad,
            'hoja' if cantidad == 1 else 'hojas',
        )
        ctk.CTkLabel(
            fila_archivo, text=descripcion,
            font=('Segoe UI Semibold', 12), text_color=TEXTO,
            anchor='w', height=29,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        if not disponibles:
            ctk.CTkLabel(
                fila_archivo, text='Procesado', width=72, height=26,
                font=('Segoe UI', 10), text_color=VERDE, anchor='e',
            ).pack(side=tk.RIGHT, padx=(4, 10))

        if not expandido:
            return

        # Hojas indentadas; conectores discontinuos como un árbol clásico.
        # No se usa CTkFrame con borde ni una tarjeta individual por hoja.
        for indice, hoja in enumerate(hojas):
            clave = (ruta, hoja)
            procesada = clave in self.procesadas
            marcada = clave in self.seleccionadas

            fila_hoja = ctk.CTkFrame(
                grupo, fg_color='transparent', height=30,
            )
            fila_hoja.pack(fill=tk.X)
            fila_hoja.pack_propagate(False)

            guia = tk.Canvas(
                fila_hoja, width=65, height=30,
                bg=LISTA, highlightthickness=0, borderwidth=0,
            )
            guia.pack(side=tk.LEFT)
            color_rama = '#50617B'
            guia.create_line(45, 0, 45, 15, fill=color_rama, dash=(2, 2))
            if indice < len(hojas) - 1:
                guia.create_line(45, 15, 45, 30,
                                 fill=color_rama, dash=(2, 2))
            guia.create_line(45, 15, 62, 15,
                             fill=color_rama, dash=(2, 2))

            variable_hoja = tk.IntVar(master=self, value=int(marcada))
            self.variables_hojas[clave] = variable_hoja
            casilla = CasillaCompacta(
                fila_hoja, variable=variable_hoja,
                habilitada=not procesada, fondo=LISTA,
                command=lambda c=clave: self._alternar_hoja(c),
            )
            casilla.pack(side=tk.LEFT, padx=(2, 7))

            etiqueta_hoja = ctk.CTkLabel(
                fila_hoja, text=hoja, height=29, anchor='w',
                text_color=TEXTO if not procesada else '#7B8CA6',
                font=('Segoe UI', 11),
            )
            etiqueta_hoja.pack(side=tk.LEFT, fill=tk.X, expand=True)
            if not procesada:
                etiqueta_hoja.bind(
                    '<Button-1>', lambda _evento, c=casilla: c.alternar(),
                )

            if procesada:
                ctk.CTkLabel(
                    fila_hoja, text='Procesada', width=78, height=26,
                    font=('Segoe UI', 10), text_color=VERDE,
                    anchor='e',
                ).pack(side=tk.RIGHT, padx=(4, 8))

    def _expandir(self, ruta):
        self.archivo_activo = ruta
        self.expandidos[ruta] = not self.expandidos.get(ruta, True)
        self._dibujar()

    def _alternar_archivo(self, ruta):
        """Marca o desmarca las hojas visibles pendientes de un mismo libro."""
        claves = {(ruta, h) for r, h in self.visibles if r == ruta}
        claves.difference_update(self.procesadas)
        if claves and claves.issubset(self.seleccionadas):
            self.seleccionadas.difference_update(claves)
        else:
            self.seleccionadas.update(claves)
        self._sincronizar_checks()

    def _alternar_hoja(self, clave):
        if clave in self.procesadas:
            return
        if clave in self.seleccionadas:
            self.seleccionadas.remove(clave)
        else:
            self.seleccionadas.add(clave)
        self._sincronizar_checks()

    def _marcar_visibles(self, marcar):
        claves = self.visibles - self.procesadas
        if marcar:
            self.seleccionadas.update(claves)
        else:
            self.seleccionadas.difference_update(claves)
        self._sincronizar_checks()

    def _sincronizar_checks(self):
        """Actualiza las casillas sin reconstruir la lista por cada clic."""
        for clave, variable in self.variables_hojas.items():
            variable.set(1 if clave in self.seleccionadas else 0)
        for archivo in self.catalogo:
            ruta = archivo['ruta']
            variable = self.variables_archivos.get(ruta)
            if variable is None:
                continue
            claves = {(ruta, h) for h in archivo['hojas']} - self.procesadas
            elegidas = len(claves & self.seleccionadas)
            variable.set(1 if claves and elegidas == len(claves) else 0)
            contador = self.etiquetas_archivos.get(ruta)
            if contador is not None:
                contador.configure(text='{} / {}'.format(elegidas, len(claves))
                                  if claves else 'Procesado')
        self._actualizar_resumen()

    def _actualizar_resumen(self):
        total = sum(len(f['hojas']) for f in self.catalogo)
        pendientes = total - len(self.procesadas)
        archivos = len({ruta for ruta, _ in self.seleccionadas})
        cantidad = len(self.seleccionadas)
        self.numero_hojas.configure(text=str(cantidad))
        self.texto_hojas.configure(text='hoja seleccionada' if cantidad == 1
                                  else 'hojas seleccionadas')
        self.texto_pendientes.configure(text='de {} hojas pendientes'.format(pendientes))
        self.texto_archivos.configure(text='{} {}'.format(
            archivos, 'archivo' if archivos == 1 else 'archivos'))
        self.boton_aceptar.configure(
            text='Usar {} {}'.format(cantidad, 'hoja' if cantidad == 1 else 'hojas'),
            state='normal' if cantidad else 'disabled',
        )

    def _aceptar(self):
        """Devuelve solo las hojas activas y sus rutas absolutas al panel."""
        if not self.seleccionadas:
            return
        seleccion = {}
        for archivo in self.catalogo:
            hojas = [h for h in archivo['hojas']
                     if (archivo['ruta'], h) in self.seleccionadas]
            if hojas:
                seleccion[archivo['ruta']] = hojas
        self.al_aceptar(seleccion)
        self.destroy()
