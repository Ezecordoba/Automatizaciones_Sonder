# -*- coding: utf-8 -*-
"""Panel oscuro de importación: Simular -> revisar diferencias -> Aplicar.

Solo hay un modo de carga. Se mantiene una firma de las planillas y la
configuración para evitar aplicar archivos distintos de los simulados. El
reporte previo devuelve además una firma del estado observado en Access.

Ninguna ventana modifica la MDB sin autorización explícita del usuario.
"""
import os
import json
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import customtkinter as ctk

from importar_estructuras import ejecutar, leer_config, resolver_ruta, ruta_config
from origen_carpeta import huella_planillas, listar_planillas
from selector_hojas import VentanaSeleccionHojas
from vista_previa import mostrar_vista_previa
from tema_oscuro import (
    aplicar_tema, FONDO, PANEL, PANEL_SEC, TEXTO, SUAVE, VERDE, AZUL, BORDE,
)


class Panel(ctk.CTk):
    """Interfaz principal compacta con terminal ampliada y vista previa única."""

    def __init__(self):
        ctk.set_appearance_mode('dark')
        ctk.set_default_color_theme('blue')
        super().__init__(fg_color=FONDO)
        # Las ventanas de selección y vista previa siguen utilizando ttk.
        # Sus estilos se conservan, mientras este panel utiliza CustomTkinter.
        aplicar_tema(self)
        self.configure(fg_color=FONDO)
        self.title('SONDER | Carga de estructuras')
        self.geometry('950x685')
        self.minsize(790, 550)
        self.clave_simulada = None
        self.clave_en_ejecucion = None
        self.huella_simulada = None
        self.ultimo_reporte_simulacion = None
        self.ventana_previa = None
        self.en_ejecucion = False
        self.vinculaciones = []  # Correspondencias creadas desde vista previa, no desde Excel.
        self.candidatos = {}    # Materiales reales en Access para elegir el anterior.
        self._respaldo_replan = None
        self._cache_lectura = None  # Filas Excel ya validadas, solo para misma huella.
        self._cache_clave = None
        self.hojas_seleccionadas = None  # {ruta absoluta: [nombres de hojas]}
        self.ventana_hojas = None
        self.cola = queue.Queue()
        self.leyenda_carpeta = tk.StringVar(value='Leyendo configuración...')
        self.leyenda_archivos = tk.StringVar(value='')
        self.leyenda_hojas = tk.StringVar(value='Hojas: todas (predeterminado)')
        self.leyenda_procesados = tk.StringVar(value='')
        self.estado = tk.StringVar(value='Preparado · Iniciá con Simular / Validar')
        self._armar()
        self._error_carpetas = None
        try:
            from inicializacion_carpetas import inicializar_carpetas
            rutas_preparadas = inicializar_carpetas()
            self._log('Carpetas preparadas: {}'.format(', '.join(
                '{}={}'.format(tipo, ruta)
                for tipo, ruta in rutas_preparadas.items()
            )))
        except Exception as exc:
            self._error_carpetas = str(exc)
            self._log('ERROR de configuracion de carpetas: {}'.format(exc))
            self.estado.set('Revisar configuracion.ini y reiniciar la aplicacion')
            self.btn_simular.configure(state='disabled')
            self.btn_hojas.configure(state='disabled')
            self.btn_actualizar.configure(state='disabled')
            messagebox.showerror('Carpetas del importador',
                                 'No se pudieron preparar las carpetas.\n\n' + str(exc))
        if self._error_carpetas is None:
            self._actualizar_lista()
        self.after(150, self._revisar_cola)

    def _armar(self):
        """Construye un panel oscuro compacto, sin alterar la lógica de carga.

        Mantiene los controles originales y dedica el mayor espacio posible al
        registro de ejecución. Las ventanas auxiliares siguen siendo externas.
        """
        tarjeta = '#202737'
        tarjeta_interna = '#273143'
        texto_secundario = '#AAB7CC'
        borde = '#35445C'
        azul_principal = '#347EF4'
        azul_hover = '#2265D5'

        base = ctk.CTkFrame(self, fg_color='transparent')
        base.pack(fill=tk.BOTH, expand=True, padx=18, pady=(13, 14))

        # Encabezado: solamente la marca y el título, sin subtítulo ni versión.
        cabecera = ctk.CTkFrame(base, fg_color='transparent')
        cabecera.pack(fill=tk.X, pady=(0, 11))
        insignia = ctk.CTkFrame(
            cabecera, width=46, height=46, corner_radius=13,
            fg_color='#254778',
        )
        insignia.pack(side=tk.LEFT, padx=(0, 14))
        insignia.pack_propagate(False)
        ctk.CTkLabel(
            insignia, text='S', font=('Segoe UI Semibold', 23),
            text_color='#EAF2FF',
        ).place(relx=0.5, rely=0.5, anchor='center')
        ctk.CTkLabel(
            cabecera, text='Carga masiva de estructuras',
            font=('Segoe UI Semibold', 27), text_color=TEXTO,
            anchor='w',
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Rutas: un único bloque de datos para centrar ambos botones
        # respecto de la altura COMPLETA del contenido, no solo de la ruta.
        origen = ctk.CTkFrame(
            base, fg_color=tarjeta, corner_radius=15,
            border_width=1, border_color=borde,
        )
        origen.pack(fill=tk.X, pady=(0, 9))

        fila_carpeta = ctk.CTkFrame(origen, fg_color='transparent')
        fila_carpeta.pack(fill=tk.X, padx=15, pady=(9, 9))
        fila_carpeta.grid_columnconfigure(0, weight=1)

        # Columna izquierda: todas las etiquetas y rutas.
        datos = ctk.CTkFrame(fila_carpeta, fg_color='transparent')
        datos.grid(row=0, column=0, sticky='ew', padx=(0, 12))
        ctk.CTkLabel(
            datos, text='RUTAS', font=('Segoe UI Semibold', 10),
            text_color='#91A8C8', anchor='w', height=16,
        ).pack(fill=tk.X)
        ctk.CTkLabel(
            datos, textvariable=self.leyenda_carpeta,
            font=('Segoe UI', 11), text_color=TEXTO, anchor='w',
            wraplength=475, justify=tk.LEFT, height=20,
        ).pack(fill=tk.X, pady=(1, 0))

        fila_datos = ctk.CTkFrame(datos, fg_color='transparent')
        fila_datos.pack(fill=tk.X, pady=(3, 1))
        ctk.CTkLabel(
            fila_datos, textvariable=self.leyenda_archivos,
            font=('Segoe UI Semibold', 11), text_color='#7DD4B0',
            anchor='w', height=19,
        ).pack(side=tk.LEFT, padx=(0, 17))
        ctk.CTkLabel(
            fila_datos, textvariable=self.leyenda_hojas,
            font=('Segoe UI', 11), text_color=texto_secundario,
            anchor='w', height=19,
        ).pack(side=tk.LEFT)
        ctk.CTkLabel(
            datos, textvariable=self.leyenda_procesados,
            font=('Segoe UI', 10), text_color=texto_secundario,
            anchor='w', wraplength=475, justify=tk.LEFT, height=18,
        ).pack(fill=tk.X)

        # Columna derecha: grid centra los botones verticalmente en toda la tarjeta.
        botones_origen = ctk.CTkFrame(fila_carpeta, fg_color='transparent')
        botones_origen.grid(row=0, column=1, sticky='e')
        self.btn_actualizar = ctk.CTkButton(
            botones_origen, text='Actualizar lista', width=124, height=32,
            corner_radius=9, fg_color=tarjeta_interna,
            hover_color='#344259', border_width=1, border_color=borde,
            font=('Segoe UI', 11), text_color=TEXTO,
            command=lambda: self._actualizar_lista(True),
        )
        self.btn_actualizar.pack(side=tk.LEFT, padx=(0, 7))
        ctk.CTkButton(
            botones_origen, text='Abrir carpeta', width=113, height=32,
            corner_radius=9, fg_color=tarjeta_interna,
            hover_color='#344259', border_width=1, border_color=borde,
            font=('Segoe UI', 11), text_color=TEXTO,
            command=self._abrir_carpeta,
        ).pack(side=tk.LEFT)

        # Acciones: sin encabezado ni espacios verticales innecesarios.
        acciones = ctk.CTkFrame(
            base, fg_color=tarjeta, corner_radius=15,
            border_width=1, border_color=borde,
        )
        acciones.pack(fill=tk.X, pady=(0, 8))
        fila_acciones = ctk.CTkFrame(acciones, fg_color='transparent')
        fila_acciones.pack(fill=tk.X, padx=13, pady=9)
        self.btn_hojas = ctk.CTkButton(
            fila_acciones, text='Seleccionar hojas', width=173, height=37,
            corner_radius=10, fg_color=tarjeta_interna,
            border_width=1, border_color='#4B678A',
            hover_color='#344662', text_color=TEXTO,
            font=('Segoe UI Semibold', 11), command=self._seleccionar_hojas,
        )
        self.btn_hojas.pack(side=tk.LEFT, padx=(0, 9))
        self.btn_simular = ctk.CTkButton(
            fila_acciones, text='Simular / Validar', width=184, height=37,
            corner_radius=10, fg_color=azul_principal, hover_color=azul_hover,
            font=('Segoe UI Semibold', 11), text_color='#FFFFFF',
            command=lambda: self._iniciar(False),
        )
        self.btn_simular.pack(side=tk.LEFT, padx=(0, 9))
        self.btn_previa = ctk.CTkButton(
            fila_acciones, text='Volver a vista previa', width=183, height=37,
            corner_radius=10, fg_color=tarjeta_interna,
            hover_color='#344259', text_color=TEXTO,
            font=('Segoe UI', 11), state='disabled',
            command=self._abrir_vista_previa,
        )
        self.btn_previa.pack(side=tk.LEFT)

        # Estado: se mantiene discreto sin quitar la barra de progreso.
        fila_estado = ctk.CTkFrame(base, fg_color='transparent')
        fila_estado.pack(fill=tk.X, pady=(0, 7))
        ctk.CTkLabel(
            fila_estado, textvariable=self.estado,
            text_color=texto_secundario, font=('Segoe UI', 11),
            anchor='w', height=21,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.progreso = ctk.CTkProgressBar(
            fila_estado, mode='indeterminate', width=140, height=7,
            corner_radius=5, fg_color=tarjeta_interna,
            progress_color=azul_principal,
        )
        self.progreso.pack(side=tk.RIGHT, padx=(15, 3))
        self.progreso.set(0)

        # Terminal: sin encabezados; crece para ocupar todo el alto restante.
        consola = ctk.CTkFrame(
            base, fg_color=tarjeta, corner_radius=15,
            border_width=1, border_color=borde,
        )
        consola.pack(fill=tk.BOTH, expand=True)
        self.texto = ctk.CTkTextbox(
            consola, font=('Consolas', 12), text_color=TEXTO,
            fg_color='#171D2A', border_width=0, corner_radius=10,
            scrollbar_button_color='#485B76',
            scrollbar_button_hover_color='#6681AA',
            wrap='word', activate_scrollbars=True,
        )
        self.texto.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        self.texto.tag_config('error', foreground='#F29D9D')
        self.texto.tag_config('ok', foreground=VERDE)
        self.texto.configure(state=tk.DISABLED)
        self._log(
            'ATENCIÓN: primero Simular / Validar. '
            'La base de datos solo se modifica tras confirmar en vista previa.'
        )

    def _log(self, mensaje):
        """Escribe mensajes en la consola integrada con desplazamiento automático."""
        self.texto.configure(state=tk.NORMAL)
        contenido = str(mensaje)
        tag = 'error' if 'ERROR' in contenido or 'ATENCIÓN' in contenido else (
            'ok' if 'COMPLETADA' in contenido else None)
        if tag:
            self.texto.insert(tk.END, contenido + '\n', tag)
        else:
            self.texto.insert(tk.END, contenido + '\n')
        self.texto.see(tk.END)
        self.texto.configure(state=tk.DISABLED)

    def _datos_carpeta(self):
        """Lee la ruta de configuración y lista las planillas sin modificarlas."""
        cfg = leer_config()
        ruta = resolver_ruta(cfg.get('ORIGEN', 'carpeta', fallback=''))
        if not ruta:
            raise ValueError('Falta ORIGEN.carpeta en configuracion.ini')
        archivos = listar_planillas(ruta,
            cfg.getboolean('ORIGEN', 'incluir_subcarpetas', fallback=False))
        return ruta, archivos

    def _clave_origen(self, ruta, archivos):
        """Firma los libros elegidos, la selección de hojas y la configuración."""
        seleccion = self.hojas_seleccionadas or {}
        datos = json.dumps(sorted((ruta, sorted(hojas)) for ruta, hojas in
                                  seleccion.items()), ensure_ascii=False).encode('utf-8')
        firma = huella_planillas(archivos, ruta_config().read_bytes() + datos)
        return (str(Path(ruta).resolve()), firma)

    def _actualizar_lista(self, mostrar_error=False):
        """Actualiza visualmente carpeta y cantidad de archivos detectados."""
        try:
            ruta, archivos = self._datos_carpeta()
            self.leyenda_carpeta.set(str(ruta))
            self.leyenda_archivos.set('{} archivo(s) disponibles'.format(len(archivos)))
            self.leyenda_hojas.set('Hojas seleccionadas: {}'.format(
                sum(len(h) for h in (self.hojas_seleccionadas or {}).values())
                if self.hojas_seleccionadas is not None else 'todas (predeterminado)'))
            cfg = leer_config()
            procesados = resolver_ruta(cfg.get('ORIGEN', 'carpeta_procesados', fallback=''))
            self.leyenda_procesados.set(
                'Destino de procesados: {}'.format(procesados or 'no configurado'))
            if not archivos and mostrar_error:
                messagebox.showwarning('Carpeta vacía', 'No hay archivos en {}'.format(ruta))
        except Exception as exc:
            self.leyenda_carpeta.set('Revisar configuración de carpeta')
            self.leyenda_archivos.set(str(exc))
            if mostrar_error:
                messagebox.showerror('Carpeta de entrada', str(exc))

    def _seleccionar_hojas(self):
        """Abre la ventana independiente; elige sin leer ni validar filas."""
        if self.en_ejecucion:
            return
        if self.ventana_hojas is not None and self.ventana_hojas.winfo_exists():
            self.ventana_hojas.lift()
            return
        try:
            carpeta, archivos = self._datos_carpeta()
            if not archivos:
                messagebox.showwarning('Carpeta vacía', 'No hay archivos Excel/ODS.')
                return
            self.ventana_hojas = VentanaSeleccionHojas(
                self, archivos, carpeta, al_aceptar=self._guardar_seleccion,
                seleccion_anterior=self.hojas_seleccionadas)
        except Exception as exc:
            messagebox.showerror('Selección de hojas', str(exc))

    def _guardar_seleccion(self, nueva):
        """Actualiza la selección y anula simulaciones de otra selección."""
        if nueva == self.hojas_seleccionadas:
            return
        self.hojas_seleccionadas = {ruta: list(hojas) for ruta, hojas in nueva.items()}
        self.clave_simulada = None
        self.huella_simulada = None
        self.ultimo_reporte_simulacion = None
        self.vinculaciones = []
        self.candidatos = {}
        self._cache_clave = None
        self._cache_lectura = None
        self.btn_previa.configure(state='disabled')
        self._cerrar_previa()
        cantidad = sum(len(h) for h in nueva.values())
        self.estado.set('{} {} elegidas · Ya podés simular'.format(
            cantidad, 'hoja' if cantidad == 1 else 'hojas'))
        self._actualizar_lista()
        self._log('Selección: {} {} de {} {}.'.format(
            cantidad, 'hoja' if cantidad == 1 else 'hojas', len(nueva),
            'archivo' if len(nueva) == 1 else 'archivos'))

    def _abrir_carpeta(self):
        """Abre la carpeta de planillas; nunca muestra el archivo .ini."""
        try:
            ruta, _ = self._datos_carpeta()
            os.startfile(str(ruta))
        except Exception as exc:
            messagebox.showerror('Carpeta', str(exc))

    def _iniciar(self, aplicar, autorizar_reemplazos=False, replan=False):
        """Inicia el trabajador, con comprobaciones previas del plan simulado."""
        if self.en_ejecucion:
            return False
        try:
            ruta, archivos = self._datos_carpeta()
            # None significa que el usuario no hizo una selección manual:
            # se simulan TODOS los archivos y TODAS sus hojas por defecto.
            # Un diccionario de selección, en cambio, limita el procesamiento
            # a las hojas elegidas mediante la ventana independiente.
            if self.hojas_seleccionadas is not None:
                seleccion = self.hojas_seleccionadas
                rutas = {str(Path(a).resolve()): a for a in archivos}
                faltantes = set(seleccion) - set(rutas)
                if faltantes:
                    raise ValueError('Algún archivo seleccionado ya no está en la carpeta. '
                                     'Volvé a seleccionar las hojas.')
                archivos = [rutas[r] for r in seleccion]
                if not archivos or not any(seleccion.values()):
                    raise ValueError('No hay hojas seleccionadas.')
            elif not archivos:
                raise ValueError('No hay archivos Excel/ODS en la carpeta de entrada.')
            clave = self._clave_origen(ruta, archivos)
        except Exception as exc:
            messagebox.showerror('Carpeta de entrada', str(exc))
            return False
        if aplicar and (clave != self.clave_simulada or not self.huella_simulada):
            messagebox.showwarning('Simulación vencida',
                'Cambiaron las planillas o la configuración desde la simulación. '
                'Volvé a ejecutar Simular / Validar.')
            return False

        self.clave_en_ejecucion = clave
        self.en_ejecucion = True
        self.btn_simular.configure(state='disabled')
        self.btn_hojas.configure(state='disabled')
        self.btn_previa.configure(state='disabled')
        self.btn_actualizar.configure(state='disabled')
        self.progreso.start()
        self.estado.set('Aplicando cambios autorizados...' if aplicar else 'Simulando materiales...')
        if not aplicar:
            if not replan:
                self.vinculaciones = []
                self._respaldo_replan = None
                self._cache_lectura = None
                self._cache_clave = None
            self.clave_simulada = None
            self.huella_simulada = None
            self.ultimo_reporte_simulacion = None
            self._cerrar_previa()
        self._log('\n--- {} ---'.format('CARGAR EN LA BASE DE DATOS' if aplicar else 'SIMULACIÓN'))
        if not aplicar and self.hojas_seleccionadas is None:
            self._log('Sin selección manual: se simularán todos los archivos y todas sus hojas.')
        # La huella SHA-256 se acaba de calcular en _clave_origen(). Si coincide
        # con la que validó Excel, podemos evitar abrir todas las hojas otra vez.
        cache = (self._cache_lectura if clave == self._cache_clave else None)
        opciones = (aplicar, autorizar_reemplazos,
                    self.huella_simulada if aplicar else None,
                    [dict(v) for v in self.vinculaciones], cache,
                    None if self.hojas_seleccionadas is None else
                    {r: list(h) for r, h in self.hojas_seleccionadas.items()})
        threading.Thread(target=self._trabajar, args=(opciones,), daemon=True).start()
        return True

    def _iniciar_desde_previa(self, autorizar_reemplazos):
        """Recibe el Sí/No de la vista previa; no vuelve a pedir cerrar ventana."""
        return self._iniciar(True, autorizar_reemplazos=autorizar_reemplazos)

    def _actualizar_vinculaciones(self, nuevas):
        """Recibe todas las correspondencias de la vista previa y recalcula.

        La base NO se modifica. Una validación de plan nueva es obligatoria antes
        de permitir Aplicar, incluso cuando el usuario solo quita un vínculo.
        """
        if self.en_ejecucion:
            return False
        anteriores = self.vinculaciones
        self._respaldo_replan = (
            [dict(v) for v in anteriores], self.clave_simulada,
            self.huella_simulada, self.ultimo_reporte_simulacion,
            self.candidatos,
        )
        self.vinculaciones = [dict(v) for v in nuevas]
        if not self._iniciar(False, replan=True):
            self.vinculaciones = anteriores
            self._respaldo_replan = None
            return False
        return True

    def _cerrar_previa(self):
        if self.ventana_previa is not None:
            try:
                if self.ventana_previa.winfo_exists():
                    self.ventana_previa.destroy()
            except tk.TclError:
                pass
            self.ventana_previa = None

    def _abrir_vista_previa(self):
        """Abre la simulación actual, con Aplicar habilitado si no hay errores."""
        if not self.ultimo_reporte_simulacion:
            messagebox.showwarning('Vista previa', 'Primero ejecutá Simular / Validar')
            return
        if self.ventana_previa is not None and self.ventana_previa.winfo_exists():
            self.ventana_previa.lift()
            self.ventana_previa.focus_set()
            return
        try:
            self.ventana_previa = mostrar_vista_previa(
                self, self.ultimo_reporte_simulacion,
                al_aplicar=self._iniciar_desde_previa,
                permitir_aplicar=bool(self.clave_simulada and not self.en_ejecucion),
                candidatos=self.candidatos, vinculaciones=self.vinculaciones,
                al_vincular=self._actualizar_vinculaciones,
            )
        except Exception as exc:
            messagebox.showerror('Vista previa', str(exc))

    def _trabajar(self, opciones):
        """Ejecuta la lectura o la escritura fuera del hilo de la interfaz Tk."""
        try:
            aplicar, autorizar, huella, vinculaciones, cache, hojas = opciones
            resultado = ejecutar(
                origen='carpeta', aplicar=aplicar,
                autorizar_reemplazos=autorizar,
                huella_esperada=huella, vinculaciones=vinculaciones,
                registros_cache=cache, hojas_seleccionadas=hojas,
                log=lambda mensaje: self.cola.put(('log', mensaje)),
            )
            self.cola.put(('ok', resultado))
        except Exception as exc:
            self.cola.put(('error', str(exc)))

    def _revisar_cola(self):
        """Actualiza Tk desde el hilo principal y gestiona el fin de la operación."""
        try:
            while True:
                accion, dato = self.cola.get_nowait()
                if accion == 'log':
                    self._log(dato)
                    continue
                self.progreso.stop()
                self.en_ejecucion = False
                self.btn_simular.configure(state='normal')
                self.btn_hojas.configure(state='normal')
                self.btn_actualizar.configure(state='normal')
                if accion == 'ok':
                    if dato['simulacion']:
                        self._respaldo_replan = None
                        hay_errores = dato.get('errores', 0) > 0
                        self.clave_simulada = None if hay_errores else self.clave_en_ejecucion
                        self.huella_simulada = None if hay_errores else dato.get('huella_plan')
                        self.ultimo_reporte_simulacion = dato['reporte']
                        self.candidatos = dato.get('candidatos', {})
                        if dato.get('registros_cache') is not None:
                            self._cache_lectura = dato['registros_cache']
                            self._cache_clave = self.clave_en_ejecucion
                        self.btn_previa.configure(state='normal')
                        self.estado.set('Simulación con errores' if hay_errores else
                                        'Simulación terminada · Revisá vista previa')
                        self._abrir_vista_previa()
                        if hay_errores:
                            messagebox.showwarning('Errores encontrados',
                                'No se puede aplicar. Revisá el reporte y corregí los errores.')
                    else:
                        self.estado.set('Aplicación terminada')
                        self._log('Operación terminada. Reporte: {}'.format(dato['reporte']))
                        movidos = dato.get('archivos_movidos', ())
                        if movidos:
                            self._log('{} archivo(s) movidos a Procesados.'.format(len(movidos)))
                        for aviso in dato.get('avisos_movimiento', ()):
                            self._log('AVISO: ' + aviso)
                        self.clave_simulada = None
                        self.huella_simulada = None
                        self.ultimo_reporte_simulacion = None
                        self.vinculaciones = []
                        self.candidatos = {}
                        self._cache_lectura = None
                        self._cache_clave = None
                        self.hojas_seleccionadas = None
                        self.btn_previa.configure(state='disabled')
                        self._cerrar_previa()
                        resumen_mov = '\n{} archivos movidos.'.format(len(movidos)) if movidos else ''
                        if dato.get('avisos_movimiento'):
                            resumen_mov += '\nRevisá los avisos de movimiento en el registro.'
                        messagebox.showinfo('Carga finalizada',
                            'Carga en la base de datos terminada.{}\nReporte: {}'.format(
                                resumen_mov, dato['reporte']))
                else:
                    self.estado.set('Error de proceso · Revisá consola')
                    self._log('ERROR: {}'.format(dato))
                    if self._respaldo_replan is not None:
                        (self.vinculaciones, clave_original, self.huella_simulada,
                         self.ultimo_reporte_simulacion,
                         self.candidatos) = self._respaldo_replan
                        self._respaldo_replan = None
                        # Nunca reutilizar plan si cambiaron los archivos.
                        self.clave_simulada = (
                            clave_original if self.clave_en_ejecucion == clave_original
                            else None)
                        self.btn_previa.configure(state='normal')
                        self._abrir_vista_previa()
                        messagebox.showerror('No se pudo vincular el material',
                            'La vinculación no es válida. Se recuperó la vista previa '
                            'anterior sin modificar la base de datos.\n\n{}'.format(dato))
                        self.clave_en_ejecucion = None
                        self._actualizar_lista()
                        continue
                    self.clave_simulada = None
                    self.huella_simulada = None
                    self.btn_previa.configure(state='disabled')
                    self._cerrar_previa()
                    messagebox.showerror('Error', str(dato))
                self.clave_en_ejecucion = None
                self._actualizar_lista()
        except queue.Empty:
            pass
        self.after(150, self._revisar_cola)


if __name__ == '__main__':
    Panel().mainloop()
