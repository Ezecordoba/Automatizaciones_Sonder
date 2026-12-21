# -*- coding: utf-8 -*-
"""Interfaz de revisión de estructuras, pensada para usuarios no técnicos.

El informe CSV proviene de la simulación de importar_estructuras.py.
Este módulo NO abre la base de datos y NO ejecuta SQL. La decisión final se delega al
panel mediante al_aplicar(autorizar_reemplazos: bool).

Las diferencias se organizan por PRODUCTO -> MATERIAL -> TALLE. Los materiales
con diferencias se resaltan en ámbar. La autorización final usa un mensaje
breve de Sí / No / Cancelar, sin abrir otra ventana de detalle.
Compatible con Python 3.8, CustomTkinter 5.2.2 y ttk.
"""

import csv
import os
from collections import Counter, OrderedDict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from vinculaciones import codigo_producto, material_texto
import tkinter as tk
from tkinter import messagebox, ttk

import customtkinter as ctk

from tema_oscuro import (
    FONDO, PANEL, PANEL_SEC, TEXTO, SUAVE, VERDE, AMARILLO, ROJO, BORDE,
)

# Identidad visual compartida con el panel y el selector de hojas.
TARJETA = '#202737'
LISTA = '#19212F'
TARJETA_INTERNA = '#273143'
BORDE_UI = '#35445C'
AZUL_UI = '#347EF4'
AZUL_HOVER = '#2265D5'
TEXTO_SUAVE = '#AAB7CC'
# Diferencias en naranja; bajas en un naranja más oscuro; errores en rojo.
NARANJA_CAMBIO = '#F4A340'
NARANJA_BAJA = '#C77932'
LETRA_CHICA = ('Segoe UI', 11)
LETRA_TITULO = ('Segoe UI Semibold', 24)
LETRA_ETIQUETA = ('Segoe UI Semibold', 10)


def _configurar_tablas(ventana):
    """Aplica estilos de árbol exclusivos de esta ventana, sin tocar otras."""
    estilo = ttk.Style(ventana)
    for nombre, alto in (('Previa', 29), ('PreviaDetalle', 31)):
        estilo.configure(
            nombre + '.Treeview',
            background=LISTA, fieldbackground=LISTA, foreground=TEXTO,
            font=('Segoe UI', 10), rowheight=alto,
            borderwidth=0, relief='flat',
        )
        estilo.configure(
            nombre + '.Treeview.Heading',
            background=TARJETA_INTERNA, foreground=TEXTO,
            font=('Segoe UI Semibold', 10), padding=(8, 8), relief='flat',
        )
        estilo.map(
            nombre + '.Treeview',
            background=[('selected', '#2D4D7C')],
            foreground=[('selected', '#FFFFFF')],
        )
        estilo.map(
            nombre + '.Treeview.Heading',
            background=[('active', '#344259')],
        )


def _tarjeta(padre, fondo=TARJETA, radio=15):
    """Tarjeta oscura consistente con la interfaz del importador."""
    return ctk.CTkFrame(
        padre, fg_color=fondo, corner_radius=radio,
        border_width=1, border_color=BORDE_UI,
    )


def _boton_secundario(padre, texto, comando, ancho=145, estado='normal'):
    return ctk.CTkButton(
        padre, text=texto, command=comando, width=ancho,
        height=35, corner_radius=9,
        fg_color=TARJETA_INTERNA, hover_color='#344259',
        border_width=1, border_color=BORDE_UI, text_color=TEXTO,
        font=LETRA_CHICA, state=estado,
    )

# Se conserva la lectura de las columnas del reporte V7 sin cambiar su formato.
COLUMNAS = (
    ('accion', 'Acción', 108),
    ('cod_prod', 'Producto', 146),
    ('cod_talle', 'Talle', 66),
    ('cod_material', 'Material', 75),
    ('cod_sub_material', 'Submaterial', 96),
    ('color', 'Color mat.', 85),
    ('campos_diferentes', 'Campos diferentes', 200),
    ('datos_actuales', 'En base de datos', 265),
    ('datos_propuestos', 'En Excel / calculado', 265),
    ('cantidad_final', 'Cantidad nueva', 107),
    ('desperdicio', 'Desperdicio', 107),
    ('porcentaje_desperdicio', '% desp.', 85),
    ('m2', 'm2', 86),
    ('m', 'Metros', 86),
    ('moldes', 'Moldes', 83),
    ('ancho_vtc', 'Ancho', 87),
    ('archivo', 'Archivo', 205),
    ('hoja', 'Hoja', 100),
    ('fila', 'Fila', 62),
    ('resultado_aplicacion', 'Resultado', 113),
    ('advertencia', 'Avisos', 200),
    ('detalle', 'Detalle', 360),
    ('material_anterior', 'Material anterior', 160),
    ('talle_anterior', 'Talle anterior', 90),
    ('ancho_anterior', 'Ancho anterior', 100),
    ('grupo_destino', 'Material destino', 160),
)
CAMPOS = tuple(columna[0] for columna in COLUMNAS)

# Etiquetas visibles: los nombres técnicos se conservan intactos en el CSV.
NOMBRE_CAMPO = {
    'cantidad': 'Cantidad',
    'm2': 'Superficie (m²)',
    'cantmoldes': 'Cantidad de moldes',
    'metrolineal': 'Metros lineales',
    'desperdicio': 'Desperdicio',
    'total_cargado': 'Total cargado',
    'completo': 'Estado del material',
    'anchovtc': 'Ancho VTC',
    'cod_material': 'Material',
    'cod_sub_material': 'Submaterial',
    'color': 'Color del material',
}
NOMBRE_ACCION = {
    'ALTA': 'Nuevo',
    'REEMPLAZAR': 'Distinto',
    'CAMBIO_CODIGOS': 'Cambio de códigos',
    'BAJA_SOBRANTE': 'Baja solicitada',
    'BAJA_ANTERIOR': 'Baja anterior solicitada',
    'ORIGEN_CONSERVADO': 'Anterior conservado',
    'SOBRANTE': 'Se conserva',
    'EXISTENTE': 'Sin cambios',
    'OMITIDO_022': 'Excluido (022)',
    'ERROR': 'Error',
    'ERROR_EXCEL': 'Error de Excel',
    'VALIDO_EXCEL': 'Validado (Excel)',
    'AVISO': 'Aviso',
}
EXPLICACION_ACCION = {
    'ALTA': 'Este material no está cargado. Se agregará si confirmás la carga.',
    'REEMPLAZAR': (
        'Este material ya existe, pero algunos datos son distintos. '
        'Se reemplazará solamente si lo autorizás.'
    ),
    'EXISTENTE': 'Este material ya existe y coincide. No se modificará.',
    'CAMBIO_CODIGOS': 'Cambiará el material anterior por el nuevo, si lo autorizás.',
    'BAJA_SOBRANTE': 'Este talle solo existe en la base de datos. Su baja fue solicitada expresamente.',
    'SOBRANTE': 'Este talle solo existe en la base de datos y se conservará sin modificaciones.',
    'BAJA_ANTERIOR': 'Se solicitó expresamente quitar el material anterior de este talle donde ya existe el nuevo.',
    'ORIGEN_CONSERVADO': 'El material anterior y el nuevo coexisten en este talle. No se eliminará el anterior.',
    'OMITIDO_022': 'El material 022 está excluido de esta importación.',
    'ERROR': 'Hay un problema con este registro. No se puede aplicar hasta resolverlo.',
    'ERROR_EXCEL': 'Hay un error de lectura o validación de la planilla.',
    'AVISO': 'Este registro tiene un aviso que conviene revisar.',
}


def leer_reporte(ruta):
    """Lee el CSV de simulación sin convertir códigos con ceros iniciales."""
    with Path(ruta).open('r', newline='', encoding='utf-8-sig') as archivo:
        lector = csv.DictReader(archivo, delimiter=';')
        faltantes = [campo for campo in CAMPOS if campo not in (lector.fieldnames or ())]
        if faltantes:
            raise ValueError('El reporte no tiene estas columnas: {}'.format(', '.join(faltantes)))
        return [{campo: fila.get(campo) or '' for campo in CAMPOS} for fila in lector]


def resumen_acciones(filas):
    """Cuenta registros por acción, incluidos los errores que bloquean la carga."""
    return Counter(fila['accion'] for fila in filas)


def _nombre_accion(accion):
    return NOMBRE_ACCION.get(accion, accion.replace('_', ' ').capitalize())


def _valor_visible(campo, valor):
    """Conserva ceros iniciales de los códigos; formatea solo magnitudes."""
    if campo in ('cod_material', 'cod_sub_material', 'color', 'cod_talle'):
        return str(valor).strip() if str(valor).strip() else '—'
    return _numero_legible(valor)


def _numero_legible(valor):
    """Muestra números con coma decimal sin redondear los valores de auditoría."""
    texto = str(valor).strip()
    if not texto:
        return '—'
    try:
        numero = Decimal(texto)
        if not numero.is_finite():
            return texto
        # format(..., 'f') evita notación científica sin perder precisión.
        texto = format(numero, 'f').rstrip('0').rstrip('.') if '.' in format(numero, 'f') else format(numero, 'f')
        return texto.replace('.', ',') or '0'
    except InvalidOperation:
        return texto


def _lista_campos(fila):
    return [x.strip() for x in fila.get('campos_diferentes', '').split(',') if x.strip()]


def _valores_campos(cadena):
    """Interpreta 'cantidad=1 | m2=0' que genera el reporte de V7."""
    valores = {}
    for fragmento in cadena.split(' | '):
        nombre, separador, valor = fragmento.partition('=')
        if separador:
            valores[nombre.strip()] = valor.strip()
    return valores


def _comparaciones_de_grupo(filas):
    """Prepara el detalle de TODOS los talles distintos de un material.

    El CSV de simulación tiene una fila por talle. Al seleccionar un nodo
    de MATERIAL (no un talle), el árbol antes limpiaba la tabla derecha.
    Esta función reutiliza exactamente los valores del CSV, sin recalcularlos.
    """
    comparaciones = []
    for fila in filas:
        accion = fila.get('accion', '')
        talle = fila.get('cod_talle') or '—'
        prefijo = 'Talle {}'.format(talle)

        if accion in ('REEMPLAZAR', 'CAMBIO_CODIGOS'):
            actuales = _valores_campos(fila.get('datos_actuales', ''))
            propuestos = _valores_campos(fila.get('datos_propuestos', ''))
            campos = _lista_campos(fila)
            # Compatibilidad con informes en los que faltase el listado de
            # campos pero sí estuvieran los pares valor actual/propuesto.
            if not campos:
                campos = [campo for campo in dict.fromkeys(
                    list(actuales) + list(propuestos)
                ) if actuales.get(campo) != propuestos.get(campo)]

            for campo in campos:
                etiqueta = '{} · {}'.format(prefijo, NOMBRE_CAMPO.get(campo, campo))
                comparaciones.append((
                    etiqueta,
                    _valor_visible(campo, actuales.get(campo, '')),
                    _valor_visible(campo, propuestos.get(campo, '')),
                ))
        elif accion == 'ALTA':
            comparaciones.append((
                '{} · Material nuevo'.format(prefijo), '—', 'Se agregará',
            ))
        elif accion == 'BAJA_SOBRANTE':
            comparaciones.append((
                '{} · Baja solicitada'.format(prefijo), 'En base de datos', 'Dar de baja',
            ))
        elif accion == 'SOBRANTE':
            comparaciones.append((
                '{} · Sobrante'.format(prefijo), 'En base de datos', 'Se conserva',
            ))
        elif accion in ('BAJA_ANTERIOR', 'ORIGEN_CONSERVADO'):
            comparaciones.append((
                '{} · Material anterior'.format(prefijo), 'Existe en base de datos',
                'Baja autorizable' if accion == 'BAJA_ANTERIOR' else 'Se conserva',
            ))
    return comparaciones


def _producto(fila):
    return fila.get('cod_prod') or 'Sin producto (error/aviso)'


def _material(fila):
    codigos = [fila.get(campo, '') for campo in ('cod_material', 'cod_sub_material', 'color')]
    destino = fila.get('grupo_destino')
    return destino if destino else (' / '.join(codigos) if all(codigos)
                                   else 'Material sin identificar')


def _resumen_grupo(filas):
    conteo = Counter(fila['accion'] for fila in filas)
    partes = []
    for accion in ('CAMBIO_CODIGOS', 'REEMPLAZAR', 'ALTA', 'BAJA_ANTERIOR', 'BAJA_SOBRANTE', 'ORIGEN_CONSERVADO', 'SOBRANTE', 'EXISTENTE', 'OMITIDO_022', 'ERROR'):
        if conteo[accion]:
            nombre = _nombre_accion(accion).lower()
            if conteo[accion] != 1:
                if accion == 'CAMBIO_CODIGOS':
                    nombre = 'cambios de códigos'
                elif accion == 'BAJA_SOBRANTE':
                    nombre = 'bajas solicitadas'
            partes.append('{} {}'.format(conteo[accion], nombre))
    if not partes:
        partes.append('{} registros'.format(len(filas)))
    return ', '.join(partes)


def _resumen_grupo_corto(filas):
    """Resumen breve para celdas de una sola línea en ttk.Treeview.

    No modifica los estados ni el informe CSV. Si un grupo contiene muchas
    categorías, los registros restantes se indican con «+N más»; su desglose
    sigue disponible al desplegar el producto o material.
    """
    conteo = Counter(fila['accion'] for fila in filas)
    # Etiquetas diferenciadas para singular/plural y alineadas con el CSV.
    etiquetas = (
        ('CAMBIO_CODIGOS', 'cambio', 'cambios'),
        ('REEMPLAZAR', 'distinto', 'distintos'),
        ('ALTA', 'nuevo', 'nuevos'),
        ('BAJA_SOBRANTE', 'baja', 'bajas'),
        ('BAJA_ANTERIOR', 'baja anterior', 'bajas anteriores'),
        ('ORIGEN_CONSERVADO', 'anterior conservado', 'anteriores conservados'),
        ('SOBRANTE', 'conservado', 'conservados'),
        ('EXISTENTE', 'sin cambios', 'sin cambios'),
        ('OMITIDO_022', 'excluido', 'excluidos'),
        ('ERROR', 'error', 'errores'),
        ('ERROR_EXCEL', 'error Excel', 'errores Excel'),
        ('AVISO', 'aviso', 'avisos'),
        ('VALIDO_EXCEL', 'validado', 'validados'),
    )
    partes = [
        (conteo[accion], '{} {}'.format(
            conteo[accion], singular if conteo[accion] == 1 else plural,
        ))
        for accion, singular, plural in etiquetas if conteo[accion]
    ]
    if not partes:
        return '{} registros'.format(len(filas))

    resumen = ' · '.join(texto for _, texto in partes)
    if len(resumen) <= 29:
        return resumen

    # En una columna de ancho limitado, priorizar el estado principal y
    # mantener visible el conteo de las categorías restantes.
    principal = partes[0][1]
    otros = sum(cantidad for cantidad, _ in partes[1:])
    return '{} · +{} más'.format(principal, otros) if otros else principal


def _resaltado_grupo(filas):
    """El grupo hereda el estado más importante de sus materiales.

    Se destaca en ámbar si contiene al menos un material con diferencias.
    Los errores se priorizan porque bloquean la carga. Este color solo
    cambia la presentación; no autoriza ni modifica datos.
    """
    acciones = {fila['accion'] for fila in filas}
    if any(accion.startswith('ERROR') for accion in acciones):
        return 'ERROR'
    # Mostrar cambios en naranja aunque el producto incluya también bajas.
    if 'CAMBIO_CODIGOS' in acciones:
        return 'CAMBIO_CODIGOS'
    if 'REEMPLAZAR' in acciones:
        return 'REEMPLAZAR'
    if 'BAJA_SOBRANTE' in acciones or 'BAJA_ANTERIOR' in acciones:
        return 'BAJA_SOBRANTE'
    if 'ORIGEN_CONSERVADO' in acciones:
        return 'ORIGEN_CONSERVADO'
    if 'ALTA' in acciones:
        return 'ALTA'
    return ''


def filtrar_filas(filas, accion='Todas', consulta='', solo_cambios=False,
                  producto='Todos', talle='Todos', campo='Todos', material=''):
    """Filtra registros en memoria sin intervenir el plan de carga ni el reporte.

    La función conserva los cuatro argumentos de la V7 y acepta filtros nuevos.
    Ningún filtro altera el conjunto de registros que se aplicará: es solo visual.
    """
    texto = consulta.casefold().strip()
    busqueda_material = material.casefold().strip()
    resultado = []
    for fila in filas:
        if accion != 'Todas' and fila['accion'] != accion:
            continue
        if solo_cambios and fila['accion'] not in ('ALTA', 'REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR', 'ORIGEN_CONSERVADO'):
            continue
        if producto != 'Todos' and _producto(fila) != producto:
            continue
        if talle != 'Todos' and fila['cod_talle'] != talle:
            continue
        if campo != 'Todos' and campo not in _lista_campos(fila):
            continue
        if busqueda_material and busqueda_material not in _material(fila).casefold():
            continue
        if texto and not any(texto in str(fila.get(c, '')).casefold() for c in CAMPOS):
            continue
        resultado.append(fila)
    return resultado


class SelectorOscuro(tk.Menubutton):
    """Menú oscuro sin el borde claro que dibuja ttk.Combobox en Windows."""

    def __init__(self, master, opciones, variable, al_cambiar, ancho=15):
        self.variable = variable
        self.al_cambiar = al_cambiar
        self.opciones = opciones  # pares (valor_interno, texto_visible)
        super().__init__(
            master, bg=PANEL_SEC, fg=TEXTO, activebackground=BORDE,
            activeforeground=TEXTO, highlightthickness=0, borderwidth=0,
            relief=tk.FLAT, indicatoron=False, anchor=tk.W, width=ancho,
            padx=9, pady=5, cursor='hand2',
        )
        self.menu = tk.Menu(
            self, tearoff=False, bg=PANEL_SEC, fg=TEXTO,
            activebackground=BORDE, activeforeground=TEXTO,
            borderwidth=0, relief=tk.FLAT,
        )
        self.configure(menu=self.menu)
        for valor, etiqueta in opciones:
            self.menu.add_command(
                label=etiqueta,
                command=lambda x=valor: self._elegir(x),
            )
        self._actualizar_etiqueta()

    def _actualizar_etiqueta(self):
        etiqueta = next((label for valor, label in self.opciones
                         if valor == self.variable.get()), self.variable.get())
        self.configure(text='{}  ▾'.format(etiqueta))

    def _elegir(self, valor):
        self.variable.set(valor)
        self._actualizar_etiqueta()
        self.al_cambiar()


class ExploradorMateriales(ctk.CTkFrame):
    """Explorador reutilizable: PRODUCTO → MATERIAL → TALLE y detalle tabular.

    Acepta filas del CSV, exclusivamente para presentarlas. Los botones de
    confirmación permanecen en la ventana que lo contiene.
    """

    def __init__(self, master, filas, solo_diferencias=False):
        super().__init__(master, fg_color='transparent')
        self.filas = list(filas)
        self.solo_diferencias = solo_diferencias
        self.filtradas = []
        self.item_fila = {}
        self.item_grupo = {}
        self.estado = tk.StringVar(value='Todas')
        self.producto = tk.StringVar(value='Todos')
        self.talle = tk.StringVar(value='Todos')
        self.campo = tk.StringVar(value='Todos')
        self.material = tk.StringVar()
        self.buscar = tk.StringVar()
        self.solo_cambios = tk.BooleanVar(value=False)
        self.leyenda = tk.StringVar()
        self.titulo_detalle = tk.StringVar(value='Seleccioná un talle para ver sus datos')
        self.descripcion = tk.StringVar(value='Elegí un producto, después un material y finalmente un talle.')
        self.aviso = tk.StringVar(value='')
        self._armar()
        self._filtrar()

    def _armar(self):
        """Filtros compactos y dos paneles con jerarquía y comparación real."""
        _configurar_tablas(self)
        filtros = _tarjeta(self)
        filtros.pack(fill=tk.X, padx=17, pady=(0, 6))
        filtros_interior = ctk.CTkFrame(filtros, fg_color='transparent')
        filtros_interior.pack(fill=tk.X, padx=11, pady=7)

        # CTkOptionMenu permite redondeos, pero las variables de filtro
        # conservan sus valores técnicos originales (no cambia filtrar_filas).
        fila_superior = ctk.CTkFrame(filtros_interior, fg_color='transparent')
        fila_superior.pack(fill=tk.X, pady=(0, 5))
        self._filtros_widgets = []

        def desplegable(etiqueta, variable, valores, ancho, comando=None):
            bloque = ctk.CTkFrame(fila_superior, fg_color='transparent')
            bloque.pack(side=tk.LEFT, padx=(0, 11))
            ctk.CTkLabel(
                bloque, text=etiqueta, font=LETRA_ETIQUETA,
                text_color='#91A8C8', height=15, anchor='w',
            ).pack(fill=tk.X, pady=(0, 1))
            menu = ctk.CTkOptionMenu(
                bloque, variable=variable, values=valores,
                width=ancho, height=29, corner_radius=8,
                fg_color=TARJETA_INTERNA, button_color='#35445A',
                button_hover_color='#456181',
                dropdown_fg_color=TARJETA_INTERNA,
                dropdown_hover_color='#344662',
                dropdown_text_color=TEXTO,
                text_color=TEXTO, font=LETRA_CHICA,
                command=comando or (lambda _v: self._filtrar()),
            )
            menu.pack()
            self._filtros_widgets.append(menu)
            return menu

        if not self.solo_diferencias:
            acciones = [a for a in (
                'ALTA', 'REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE',
                'BAJA_ANTERIOR', 'ORIGEN_CONSERVADO',
                'SOBRANTE', 'EXISTENTE', 'OMITIDO_022', 'ERROR',
            ) if any(f['accion'] == a for f in self.filas)]
            nombres = {'Todos': 'Todos'}
            nombres.update({_nombre_accion(a): a for a in acciones})
            self.estado_visible = tk.StringVar(master=self, value='Todos')

            def estado_cambiado(valor):
                self.estado.set(nombres[valor])
                self._filtrar()

            desplegable('ESTADO', self.estado_visible,
                        list(nombres), 145, estado_cambiado)

        productos = ['Todos'] + sorted({_producto(f) for f in self.filas})
        desplegable('PRODUCTO', self.producto, productos, 195)

        talles = ['Todos'] + sorted({f['cod_talle'] for f in self.filas if f['cod_talle']})
        desplegable('TALLE', self.talle, talles, 92)

        campos = ['Todos'] + sorted({c for f in self.filas for c in _lista_campos(f)})
        nombres_campos = {'Todos': 'Todos'}
        nombres_campos.update({NOMBRE_CAMPO.get(c, c): c for c in campos if c != 'Todos'})
        self.campo_visible = tk.StringVar(master=self, value='Todos')

        def campo_cambiado(valor):
            self.campo.set(nombres_campos[valor])
            self._filtrar()

        desplegable('DATO QUE CAMBIA', self.campo_visible,
                    list(nombres_campos), 198, campo_cambiado)

        fila_busqueda = ctk.CTkFrame(filtros_interior, fg_color='transparent')
        fila_busqueda.pack(fill=tk.X)
        entrada_comun = dict(
            height=29, corner_radius=8, fg_color=LISTA,
            border_width=1, border_color=BORDE_UI,
            text_color=TEXTO, font=LETRA_CHICA,
            placeholder_text_color='#879AB6',
        )
        ctk.CTkEntry(
            fila_busqueda, textvariable=self.material,
            placeholder_text='Filtrar material...', width=213,
            **entrada_comun
        ).pack(side=tk.LEFT, padx=(0, 9))
        ctk.CTkEntry(
            fila_busqueda, textvariable=self.buscar,
            placeholder_text='Buscar producto, código o dato...',
            **entrada_comun
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 12))
        if not self.solo_diferencias:
            ctk.CTkCheckBox(
                fila_busqueda, text='Solo nuevos o distintos',
                variable=self.solo_cambios, command=self._filtrar,
                checkbox_width=17, checkbox_height=17,
                corner_radius=4, border_width=1,
                fg_color=AZUL_UI, hover_color=AZUL_HOVER,
                border_color='#8197B9', text_color=TEXTO,
                font=LETRA_CHICA,
            ).pack(side=tk.RIGHT, padx=(1, 3))
        self.material.trace_add('write', lambda *_: self._filtrar())
        self.buscar.trace_add('write', lambda *_: self._filtrar())

        # Presentación de datos: árbol genuino de ttk en una tarjeta CTk.
        # No se sustituye por etiquetas, para conservar selección y nodos.
        zona = ctk.CTkFrame(self, fg_color='transparent')
        zona.pack(fill=tk.BOTH, expand=True, padx=17, pady=(0, 2))
        # Proporción 60/40: más lugar para estados largos en el árbol.
        zona.grid_columnconfigure(0, weight=3, uniform='columnas')
        zona.grid_columnconfigure(1, weight=2, uniform='columnas')
        zona.grid_rowconfigure(0, weight=1)

        izquierda = _tarjeta(zona)
        izquierda.grid(row=0, column=0, sticky='nsew', padx=(0, 6))
        derecha = _tarjeta(zona)
        derecha.grid(row=0, column=1, sticky='nsew', padx=(6, 0))
        for marco in (izquierda, derecha):
            marco.grid_rowconfigure(1, weight=1)
            marco.grid_columnconfigure(0, weight=1)

        encabezado_arbol = ctk.CTkFrame(izquierda, fg_color='transparent')
        encabezado_arbol.grid(
            row=0, column=0, sticky='ew', padx=14, pady=(9, 5),
        )
        ctk.CTkLabel(
            encabezado_arbol, text='PRODUCTOS Y MATERIALES',
            font=LETRA_ETIQUETA, text_color='#91A8C8',
            height=18, anchor='w',
        ).pack(side=tk.LEFT)
        ctk.CTkLabel(
            encabezado_arbol, textvariable=self.leyenda,
            font=('Segoe UI', 9), text_color=TEXTO_SUAVE,
            height=18, anchor='e',
        ).pack(side=tk.RIGHT)

        arbol = ctk.CTkFrame(izquierda, fg_color=LISTA, corner_radius=10)
        arbol.grid(row=1, column=0, sticky='nsew', padx=9, pady=(0, 7))
        arbol.grid_columnconfigure(0, weight=1)
        arbol.grid_rowconfigure(0, weight=1)
        self.tabla = ttk.Treeview(
            arbol, columns=('estado', 'cantidad'), show='tree headings',
            selectmode='browse', height=5, style='Previa.Treeview',
        )
        # Encabezados y valores comparten anclaje: texto a la izquierda,
        # conteos centrados. Se reserva más espacio para el estado abreviado.
        self.tabla.heading('#0', text='Producto → Material → Talle', anchor=tk.W)
        self.tabla.heading('estado', text='Situación', anchor=tk.W)
        self.tabla.heading('cantidad', text='Filas', anchor=tk.CENTER)
        self.tabla.column('#0', width=285, minwidth=180,
                          anchor=tk.W, stretch=True)
        self.tabla.column('estado', width=222, minwidth=215,
                          anchor=tk.W, stretch=False)
        self.tabla.column('cantidad', width=47, minwidth=42,
                          anchor=tk.CENTER, stretch=False)
        for tag, color in (
            ('REEMPLAZAR', NARANJA_CAMBIO),
            ('CAMBIO_CODIGOS', NARANJA_CAMBIO),
            ('BAJA_SOBRANTE', NARANJA_BAJA),
            ('BAJA_ANTERIOR', NARANJA_BAJA),
            ('ORIGEN_CONSERVADO', NARANJA_BAJA),
            ('ALTA', VERDE), ('ERROR', ROJO),
        ):
            self.tabla.tag_configure(
                tag, foreground=color,
                background='#312C28' if tag in ('REEMPLAZAR', 'CAMBIO_CODIGOS')
                else LISTA,
            )
        self.tabla.grid(row=0, column=0, sticky='nsew', padx=(8, 0), pady=8)
        scroll_y = ttk.Scrollbar(arbol, orient=tk.VERTICAL, command=self.tabla.yview)
        scroll_y.grid(row=0, column=1, sticky='ns', pady=8, padx=(0, 6))
        self.tabla.configure(yscrollcommand=scroll_y.set)
        self.tabla.bind('<<TreeviewSelect>>', self._seleccionado)

        ctk.CTkLabel(
            derecha, text='DETALLE DEL MATERIAL',
            font=LETRA_ETIQUETA, text_color='#91A8C8',
            height=18, anchor='w',
        ).grid(row=0, column=0, sticky='ew', padx=15, pady=(9, 5))
        detalle = ctk.CTkFrame(derecha, fg_color='transparent')
        detalle.grid(row=1, column=0, sticky='nsew', padx=12, pady=(0, 7))
        detalle.grid_rowconfigure(1, weight=1)
        detalle.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            detalle, textvariable=self.titulo_detalle,
            font=('Segoe UI Semibold', 14), text_color=TEXTO,
            justify=tk.LEFT, anchor='w', wraplength=430,
        ).grid(row=0, column=0, sticky='ew', pady=(0, 2))
        # La descripción explicativa se conserva como dato interno, pero no
        # ocupa una fila en pantalla. El espacio pasa a la tabla comparativa.
        cuadro = ctk.CTkFrame(detalle, fg_color=LISTA, corner_radius=10)
        cuadro.grid(row=1, column=0, sticky='nsew', pady=(5, 0))
        cuadro.grid_rowconfigure(0, weight=1)
        cuadro.grid_columnconfigure(0, weight=1)
        self.comparacion = ttk.Treeview(
            cuadro, columns=('dato', 'actual', 'nuevo'),
            show='headings', selectmode='none',
            style='PreviaDetalle.Treeview', height=5,
        )
        # Las columnas de valores quedan centradas bajo su propio título;
        # la descripción del dato mantiene alineación a la izquierda.
        for columna, titulo in (
            ('dato', 'Dato'), ('actual', 'En base de datos'),
            ('nuevo', 'En archivo'),
        ):
            anclaje = tk.W if columna == 'dato' else tk.CENTER
            self.comparacion.heading(columna, text=titulo, anchor=anclaje)
        self.comparacion.column('dato', width=160, minwidth=100,
                               anchor=tk.W, stretch=True)
        self.comparacion.column('actual', width=125, minwidth=85,
                               anchor=tk.CENTER, stretch=True)
        self.comparacion.column('nuevo', width=125, minwidth=85,
                               anchor=tk.CENTER, stretch=True)
        self.comparacion.grid(row=0, column=0, sticky='nsew', padx=(7, 0), pady=7)
        scroll_d = ttk.Scrollbar(cuadro, orient=tk.VERTICAL,
                                 command=self.comparacion.yview)
        scroll_d.grid(row=0, column=1, sticky='ns', pady=7, padx=(0, 6))
        self.comparacion.configure(yscrollcommand=scroll_d.set)
        self.etiqueta_aviso = ctk.CTkLabel(
            detalle, textvariable=self.aviso, font=('Segoe UI', 10),
            text_color=TEXTO_SUAVE, justify=tk.LEFT, anchor='w',
            wraplength=420, height=18,
        )
        self.etiqueta_aviso.grid(
            row=2, column=0, sticky='ew', pady=(6, 0),
        )

        def mostrar_aviso(*_):
            # Los avisos importantes se muestran; el texto genérico no ocupa
            # espacio en la vista previa.
            if self.aviso.get():
                self.etiqueta_aviso.grid()
            else:
                self.etiqueta_aviso.grid_remove()

        self.aviso.trace_add('write', mostrar_aviso)
        mostrar_aviso()

    def _filtrar(self):
        self.filtradas = filtrar_filas(
            self.filas, accion=self.estado.get(), consulta=self.buscar.get(),
            solo_cambios=self.solo_cambios.get(), producto=self.producto.get(),
            talle=self.talle.get(), campo=self.campo.get(),
            material=self.material.get(),
        )
        self._dibujar()

    def _dibujar(self):
        """Crea nodos de producto/material y hojas de talle; solo cambia la vista."""
        self.tabla.delete(*self.tabla.get_children())
        self.item_fila.clear()
        self.item_grupo.clear()
        grupos = OrderedDict()
        for fila in self.filtradas:
            grupos.setdefault(_producto(fila), OrderedDict()).setdefault(
                _material(fila), []).append(fila)
        for producto, materiales in sorted(grupos.items()):
            todas = [f for filas in materiales.values() for f in filas]
            prod_id = self.tabla.insert(
                '', 'end', text=producto,
                values=(_resumen_grupo_corto(todas), len(todas)), open=True,
                tags=(_resaltado_grupo(todas),) if _resaltado_grupo(todas) else (),
            )
            self.item_grupo[prod_id] = (producto, None, todas)
            for material, filas in sorted(materiales.items()):
                # Solo el primer material aparece desplegado inicialmente:
                # se ve la jerarquía de productos sin inundar la pantalla.
                primer_material = not any(g[1] is not None for g in self.item_grupo.values())
                estado_grupo = _resaltado_grupo(filas)
                nombre_material = 'Material {}'.format(material)
                if estado_grupo in ('REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'ORIGEN_CONSERVADO'):
                    nombre_material += '  ·  REVISAR'
                vinculado = next((f.get('material_anterior') for f in filas
                                  if f['accion'] == 'CAMBIO_CODIGOS'), '')
                if vinculado:
                    nombre_material = 'Material {}  →  {}'.format(vinculado, material)
                mat_id = self.tabla.insert(
                    prod_id, 'end', text=nombre_material,
                    values=(_resumen_grupo_corto(filas), len(filas)),
                    open=primer_material, tags=(estado_grupo,) if estado_grupo else (),
                )
                self.item_grupo[mat_id] = (producto, material, filas)
                for fila in sorted(filas, key=lambda f: (f['cod_talle'], f['fila'])):
                    accion = fila['accion']
                    indice = self.tabla.insert(
                        mat_id, 'end',
                        text='Talle {}{}'.format(fila['cod_talle'] or '—',
                                                 ' · Ancho {}'.format(_numero_legible(fila['ancho_vtc']))
                                                 if fila['ancho_vtc'] and fila['ancho_vtc'] != '0' else ''),
                        values=(_nombre_accion(accion), ''),
                        tags=(accion if accion in ('REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR', 'ORIGEN_CONSERVADO', 'ALTA', 'ERROR') else '',),
                    )
                    self.item_fila[indice] = fila
        self.leyenda.set('Mostrando {} de {} registros · {} producto(s)'.format(
            len(self.filtradas), len(self.filas), len(grupos)))
        self._limpiar_detalle()
        if self.filtradas:
            # El detalle se carga al seleccionar un talle. Se muestra de entrada
            # el primer material para evitar una tabla en blanco poco orientadora.
            primer = next(iter(self.item_fila), None)
            if primer is not None:
                self.tabla.selection_set(primer)
                self.tabla.yview_moveto(0)
                self._mostrar_fila(self.item_fila[primer])
        else:
            self.titulo_detalle.set('No hay resultados con estos filtros')
            self.descripcion.set('Probá quitar alguno de los filtros para ver más materiales.')

    def _limpiar_detalle(self):
        self.comparacion.delete(*self.comparacion.get_children())
        self.titulo_detalle.set('Seleccioná un talle para ver sus datos')
        self.descripcion.set('Elegí un producto, un material y luego un talle.')
        self.aviso.set('')

    def _seleccionado(self, _evento):
        seleccion = self.tabla.selection()
        if not seleccion:
            return
        item_id = seleccion[0]
        if item_id in self.item_fila:
            self._mostrar_fila(self.item_fila[item_id])
        else:
            self._mostrar_grupo(self.item_grupo.get(item_id))

    def _mostrar_grupo(self, grupo):
        """Muestra las diferencias al seleccionar un MATERIAL o PRODUCTO.

        Antes esta selección vaciaba el panel derecho. Ahora presenta la
        comparación de cada talle distinto, sin exigir seleccionar la hoja
        individual del árbol. La selección de un talle sigue usando
        _mostrar_fila y conserva su comportamiento original.
        """
        self._limpiar_detalle()
        if not grupo:
            return

        producto, material, filas = grupo
        self.titulo_detalle.set(
            producto if material is None else '{} · {}'.format(producto, material)
        )
        self.descripcion.set('{} registro(s): {}.'.format(
            len(filas), _resumen_grupo(filas)))

        # Un producto puede reunir varios materiales con el mismo talle.
        # En ese nivel mostramos un resumen, para no atribuir diferencias
        # numéricas de un material a otro. Al elegir el material se ven
        # los valores exactos por talle.
        if material is None:
            materiales = {_material(fila) for fila in filas}
            distintos = sum(fila['accion'] in ('REEMPLAZAR', 'CAMBIO_CODIGOS')
                            for fila in filas)
            self.comparacion.insert('', 'end', values=(
                'Materiales', str(len(materiales)), '{} talle(s) distintos'.format(distintos),
            ))
            return

        diferencias = _comparaciones_de_grupo(filas)
        if diferencias:
            for valores in diferencias:
                self.comparacion.insert('', 'end', values=valores)
        else:
            # Mostrar un estado fiel incluso si el grupo tiene solo errores,
            # avisos o registros excluidos (no tratarlos como coincidencias).
            solo_coincidencias = all(fila['accion'] == 'EXISTENTE' for fila in filas)
            self.comparacion.insert('', 'end', values=(
                'Estado del material',
                'Coincide' if solo_coincidencias else _resumen_grupo_corto(filas),
                '{} talle(s)'.format(len(filas)),
            ))

        avisos = [fila.get('advertencia') or fila.get('detalle', '')
                 for fila in filas if fila.get('accion', '').startswith('ERROR')
                 or fila.get('accion') in ('ORIGEN_CONSERVADO', 'BAJA_ANTERIOR')]
        if avisos:
            self.aviso.set(avisos[0])

    def _mostrar_fila(self, fila):
        """Muestra una fila por DATO cambiado: actual y propuesto lado a lado."""
        self.comparacion.delete(*self.comparacion.get_children())
        accion = fila['accion']
        self.titulo_detalle.set('{} · Talle {} · {}'.format(
            _producto(fila), fila['cod_talle'] or '—', _material(fila)))
        self.descripcion.set('{} — {}'.format(
            _nombre_accion(accion), EXPLICACION_ACCION.get(accion, 'Registro de simulación.')))
        if accion in ('REEMPLAZAR', 'CAMBIO_CODIGOS'):
            actuales = _valores_campos(fila['datos_actuales'])
            nuevos = _valores_campos(fila['datos_propuestos'])
            campos = _lista_campos(fila)
            if not campos:
                campos = [campo for campo in dict.fromkeys(
                    list(actuales) + list(nuevos)
                ) if actuales.get(campo) != nuevos.get(campo)]
            for campo in campos:
                self.comparacion.insert('', 'end', values=(
                    NOMBRE_CAMPO.get(campo, campo),
                    _valor_visible(campo, actuales.get(campo, '')),
                    _valor_visible(campo, nuevos.get(campo, '')),
                ))
        elif accion in ('ALTA', 'EXISTENTE', 'VALIDO_EXCEL'):
            datos = (
                ('Cantidad', fila['cantidad_final']),
                ('Superficie (m²)', fila['m2']),
                ('Metros lineales', fila['m']),
                ('Moldes', fila['moldes']),
                ('Desperdicio', fila['desperdicio']),
            )
            for etiqueta, valor in datos:
                if valor != '':
                    self.comparacion.insert('', 'end', values=(
                        etiqueta, '—' if accion == 'ALTA' else 'Coincide',
                        _numero_legible(valor),
                    ))
        elif accion in ('SOBRANTE', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR', 'ORIGEN_CONSERVADO'):
            self.comparacion.insert('', 'end', values=(
                'Identificación en la base de datos', fila.get('material_anterior') or
                ' / '.join(fila[c] for c in ('cod_material','cod_sub_material','color')),
                'Conservar' if accion in ('SOBRANTE', 'ORIGEN_CONSERVADO') else 'Dar de baja',
            ))
        self.aviso.set(fila['advertencia'] or (
            fila['detalle'] if accion.startswith('ERROR')
            or accion in ('AVISO', 'ORIGEN_CONSERVADO', 'BAJA_ANTERIOR') else ''
        ))


class VentanaVistaPrevia(ctk.CTkToplevel):
    """Vista previa principal; Aplicar solicita la decisión antes de escribir."""

    def __init__(self, master, ruta, al_aplicar=None, permitir_aplicar=True,
                 candidatos=None, vinculaciones=None, al_vincular=None):
        ctk.set_appearance_mode('dark')
        super().__init__(master, fg_color=FONDO)
        self.title('SONDER | Vista previa de estructuras')
        alto = min(760, max(555, self.winfo_screenheight() - 95))
        ancho = min(1250, max(900, self.winfo_screenwidth() - 55))
        self.geometry('{}x{}'.format(ancho, alto))
        self.minsize(850, 540)
        self.ruta = str(Path(ruta))
        self.filas = leer_reporte(ruta)
        self.resumen = resumen_acciones(self.filas)
        self.al_aplicar = al_aplicar
        self.al_vincular = al_vincular
        self.candidatos = candidatos or {}
        self.vinculaciones = [dict(v) for v in (vinculaciones or [])]
        # Incluso si todo coincide, permitir finalizar la revisión para que
        # las hojas queden registradas como procesadas y se archiven sus libros.
        self.permitir_aplicar = bool(
            permitir_aplicar and
            not any(f['accion'].startswith('ERROR') for f in self.filas)
        )
        self._armar()
        self.transient(master)

    def _armar(self):
        """Interfaz de revisión refinada, sin cambios en la lógica de carga."""
        cabecera = ctk.CTkFrame(self, fg_color='transparent')
        cabecera.pack(fill=tk.X, padx=19, pady=(10, 7))
        ctk.CTkLabel(
            cabecera, text='Vista previa de estructuras',
            font=LETRA_TITULO, text_color=TEXTO, anchor='w', height=32,
        ).pack(fill=tk.X)
        contadores = ctk.CTkFrame(cabecera, fg_color='transparent')
        contadores.pack(fill=tk.X)
        resumenes = (
            ('NUEVOS', self.resumen['ALTA'], VERDE),
            ('REEMPLAZOS', self.resumen['REEMPLAZAR'] + self.resumen['CAMBIO_CODIGOS'], NARANJA_CAMBIO),
            ('SIN CAMBIOS', self.resumen['EXISTENTE'], TEXTO),
            ('SOBRANTES', self.resumen['SOBRANTE'] + self.resumen['ORIGEN_CONSERVADO'], SUAVE),
            ('BAJAS', self.resumen['BAJA_SOBRANTE'] + self.resumen['BAJA_ANTERIOR'], NARANJA_BAJA),
            ('ERRORES', sum(n for a, n in self.resumen.items()
                           if a.startswith('ERROR')), ROJO),
        )
        for indice, (etiqueta, numero, color) in enumerate(resumenes):
            tarjeta = _tarjeta(contadores, radio=12)
            tarjeta.pack(
                side=tk.LEFT, fill=tk.X, expand=True,
                padx=(0, 0 if indice == len(resumenes) - 1 else 8),
            )
            ctk.CTkLabel(
                tarjeta, text=etiqueta, font=LETRA_ETIQUETA,
                text_color='#91A8C8', anchor='w', height=15,
            ).pack(fill=tk.X, padx=12, pady=(6, 0))
            ctk.CTkLabel(
                tarjeta, text=str(numero),
                font=('Segoe UI Semibold', 20), text_color=color,
                anchor='w', height=25,
            ).pack(fill=tk.X, padx=12, pady=(0, 6))

        # El pie se construye antes del explorador, de forma que permanece
        # siempre visible al reducir la ventana o usar escalado de Windows.
        pie = ctk.CTkFrame(self, fg_color='transparent')
        pie.pack(side=tk.BOTTOM, fill=tk.X, padx=19, pady=(5, 10))
        hay_cambios = any(self.resumen[accion] for accion in (
            'ALTA', 'REEMPLAZAR', 'CAMBIO_CODIGOS', 'BAJA_SOBRANTE', 'BAJA_ANTERIOR',
        ))
        _boton_secundario(
            pie, 'Cerrar sin cargar', self.destroy, ancho=145,
        ).pack(side=tk.RIGHT)
        self.boton_aplicar = ctk.CTkButton(
            pie,
            text='Continuar con la carga' if hay_cambios else 'Finalizar revisión',
            width=191, height=35, corner_radius=9,
            fg_color=AZUL_UI, hover_color=AZUL_HOVER,
            text_color='#FFFFFF', font=('Segoe UI Semibold', 11),
            command=self._pedir_aplicacion,
            state='normal' if self.permitir_aplicar else 'disabled',
        )
        self.boton_aplicar.pack(side=tk.RIGHT, padx=(0, 9))
        _boton_secundario(
            pie, 'Abrir reporte CSV', self._abrir_csv, ancho=147,
        ).pack(side=tk.RIGHT, padx=(0, 9))
        # La vinculación sigue disponible; al integrarse en el pie deja
        # libre toda la altura de la banda explicativa anterior.
        self.boton_vincular = _boton_secundario(
            pie, 'Vincular varios materiales',
            self._abrir_vinculador, ancho=198,
            estado='normal' if self.candidatos and self.al_vincular else 'disabled',
        )
        self.boton_vincular.pack(side=tk.LEFT)

        self.explorador = ExploradorMateriales(self, self.filas)
        self.explorador.pack(fill=tk.BOTH, expand=True)
        self.tabla = self.explorador.tabla

    def _grupo_seleccionado(self):
        """Extrae producto y triple nuevo del nodo elegido en el explorador."""
        ids = self.explorador.tabla.selection()
        if not ids:
            return None
        item_id = ids[0]
        fila = self.explorador.item_fila.get(item_id)
        if fila is None:
            grupo = self.explorador.item_grupo.get(item_id)
            if not grupo or grupo[1] is None or not grupo[2]:
                return None
            fila = grupo[2][0]
        destino = _material(fila)
        nuevo = tuple(x.strip() for x in destino.split('/'))
        if len(nuevo) != 3 or any(not x for x in nuevo):
            return None
        prod = codigo_producto(fila['cod_prod'])
        talles = sorted({f['cod_talle'] for f in self.filas
                        if codigo_producto(f['cod_prod']) == prod
                        and _material(f) == destino
                        and f['archivo'] != 'ACCESS (registro anterior)'})
        if not talles:
            return None
        return prod, nuevo, talles

    def _abrir_vinculador(self):
        """Prepara VARIAS correspondencias en memoria y recalcula SOLO UNA VEZ.

        Abrir, elegir o quitar vínculos nunca consulta la base de datos ni ejecuta una
        simulación. El callback `al_vincular` se llama una única vez al guardar
        todas las correspondencias. Cancelar descarta los cambios de esta ventana.
        """
        if not self.al_vincular or not self.candidatos:
            return

        grupos = {}
        for fila in self.filas:
            if fila['archivo'] == 'ACCESS (registro anterior)':
                continue
            if fila['accion'] not in ('ALTA', 'CAMBIO_CODIGOS'):
                continue
            producto = codigo_producto(fila['cod_prod'])
            nuevo = tuple(x.strip() for x in _material(fila).split('/'))
            if len(nuevo) != 3:
                continue
            grupos.setdefault((producto, nuevo), set()).add(fila['cod_talle'])

        # Incluir vínculos ya confirmados aunque todos sus registros sean cambios.
        for vinculo in self.vinculaciones:
            clave = (vinculo['producto'], tuple(vinculo['nuevo']))
            if clave not in grupos:
                grupos[clave] = {f['cod_talle'] for f in self.filas
                                 if f['archivo'] != 'ACCESS (registro anterior)'
                                 and codigo_producto(f['cod_prod']) == clave[0]
                                 and _material(f) == material_texto(clave[1])}
        grupos = {clave: talles for clave, talles in grupos.items() if talles}
        if not grupos:
            messagebox.showinfo('Sin materiales nuevos',
                'No hay materiales nuevos del archivo para vincular con la base de datos.',
                parent=self)
            return

        originales = {
            (v['producto'], tuple(v['nuevo'])):
                {k: valor for k, valor in v.items() if k != 'baja_coexistentes'}
            for v in self.vinculaciones
        }
        pendientes = {k: dict(v) for k, v in originales.items()}
        seleccion_actual = self._grupo_seleccionado()
        preferida = (seleccion_actual[0], seleccion_actual[1]) if seleccion_actual else None

        # Modal independiente con la misma identidad visual del panel Sonder.
        # Únicamente se sustituye la presentación: las correspondencias,
        # validaciones y el callback final siguen funcionando como antes.
        dialogo = ctk.CTkToplevel(self, fg_color=FONDO)
        dialogo.title('SONDER | Vincular materiales')
        ancho = min(1180, self.winfo_screenwidth() - 65)
        alto = min(620, self.winfo_screenheight() - 115)
        izquierda_pantalla = max(0, (self.winfo_screenwidth() - ancho) // 2)
        arriba_pantalla = max(0, (self.winfo_screenheight() - alto) // 2)
        dialogo.geometry('{}x{}+{}+{}'.format(
            ancho, alto, izquierda_pantalla, arriba_pantalla,
        ))
        dialogo.minsize(820, 470)
        dialogo.transient(self)

        # Las tablas siguen siendo ttk.Treeview para preservar la selección,
        # orden, desplazamiento y eventos que necesita el vinculador.
        estilo = ttk.Style(dialogo)
        estilo.configure(
            'Vinculo.Treeview',
            background=LISTA, fieldbackground=LISTA, foreground=TEXTO,
            font=('Segoe UI', 10), rowheight=31,
            borderwidth=0, relief='flat',
        )
        estilo.configure(
            'Vinculo.Treeview.Heading',
            background=TARJETA_INTERNA, foreground=TEXTO,
            font=('Segoe UI Semibold', 10), padding=(8, 9),
            borderwidth=0, relief='flat',
        )
        estilo.map(
            'Vinculo.Treeview',
            background=[('selected', '#2D4D7C')],
            foreground=[('selected', '#FFFFFF')],
        )
        estilo.map(
            'Vinculo.Treeview.Heading',
            background=[('active', '#344259')],
        )

        base = ctk.CTkFrame(dialogo, fg_color='transparent')
        base.pack(fill=tk.BOTH, expand=True, padx=19, pady=(13, 14))

        # Encabezado compacto, sin instructivos que resten espacio a las tablas.
        cabecera = ctk.CTkFrame(base, fg_color='transparent')
        cabecera.pack(fill=tk.X, pady=(0, 9))
        ctk.CTkLabel(
            cabecera, text='Vincular materiales',
            font=LETRA_TITULO, text_color=TEXTO,
            anchor='w', height=35,
        ).pack(side=tk.LEFT)
        contador = tk.StringVar(master=dialogo)
        ctk.CTkLabel(
            cabecera, textvariable=contador,
            text_color=TEXTO_SUAVE,
            font=('Segoe UI Semibold', 11), height=28,
        ).pack(side=tk.RIGHT)

        busqueda = tk.StringVar(master=dialogo, value='')
        ctk.CTkEntry(
            base, textvariable=busqueda,
            placeholder_text='Buscar producto o material...',
            height=35, corner_radius=9,
            fg_color=TARJETA, border_color=BORDE_UI,
            text_color=TEXTO,
            font=LETRA_CHICA,
        ).pack(fill=tk.X, pady=(0, 10))

        cuerpo = ctk.CTkFrame(base, fg_color='transparent')
        cuerpo.pack(fill=tk.BOTH, expand=True)
        cuerpo.columnconfigure(0, weight=7, uniform='materiales')
        cuerpo.columnconfigure(1, weight=6, uniform='materiales')
        cuerpo.rowconfigure(0, weight=1)

        izquierda = _tarjeta(cuerpo, radio=14)
        izquierda.grid(row=0, column=0, sticky='nsew', padx=(0, 9))
        derecha = _tarjeta(cuerpo, radio=14)
        derecha.grid(row=0, column=1, sticky='nsew')

        ctk.CTkLabel(
            izquierda, text='MATERIALES DEL EXCEL',
            font=LETRA_ETIQUETA, text_color='#91A8C8',
            anchor='w', height=22,
        ).pack(fill=tk.X, padx=13, pady=(10, 7))
        # Cabecera: título a la izquierda y opción de baja a la derecha.
        encabezado_bd = ctk.CTkFrame(derecha, fg_color='transparent', height=28)
        encabezado_bd.pack(fill=tk.X, padx=10, pady=(8, 5))
        encabezado_bd.pack_propagate(False)

        ctk.CTkLabel(
            encabezado_bd, text='MATERIALES EN LA BASE DE DATOS',
            font=LETRA_ETIQUETA, text_color='#91A8C8',
            anchor='w', height=24,
        ).pack(side=tk.LEFT)

        baja = tk.BooleanVar(master=dialogo, value=False)
        ctk.CTkCheckBox(
            encabezado_bd, variable=baja,
            text='Solicitar baja de talles sobrantes',
            checkbox_width=16, checkbox_height=16, corner_radius=4,
            border_width=2, fg_color=AZUL_UI, hover_color=AZUL_HOVER,
            border_color='#8197B9', text_color=TEXTO,
            font=('Segoe UI', 14),
        ).pack(side=tk.RIGHT)

        marco_excel = ctk.CTkFrame(
            izquierda, fg_color=LISTA, corner_radius=9,
        )
        marco_excel.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        marco_excel.columnconfigure(0, weight=1)
        marco_excel.rowconfigure(0, weight=1)
        tabla_excel = ttk.Treeview(
            marco_excel, columns=('producto', 'nuevo', 'talles', 'estado'),
            show='headings', selectmode='browse', height=8,
            style='Vinculo.Treeview',
        )
        for campo, titulo, ancho_col in (
            ('producto', 'Producto', 104),
            ('nuevo', 'Material nuevo', 137),
            ('talles', 'Talles', 62),
            ('estado', 'Reemplaza a', 150),
        ):
            anclaje = tk.CENTER if campo == 'talles' else tk.W
            tabla_excel.heading(campo, text=titulo, anchor=anclaje)
            tabla_excel.column(
                campo, width=ancho_col, minwidth=55,
                anchor=anclaje, stretch=(campo == 'estado'),
            )
        tabla_excel.tag_configure('vinculado', foreground=AMARILLO)
        tabla_excel.grid(row=0, column=0, sticky='nsew')
        scroll_excel = ctk.CTkScrollbar(
            marco_excel, orientation='vertical', command=tabla_excel.yview,
            width=12, fg_color=LISTA, button_color='#4C5D76',
            button_hover_color='#6A809F',
        )
        scroll_excel.grid(row=0, column=1, sticky='ns', padx=(2, 2))
        tabla_excel.configure(yscrollcommand=scroll_excel.set)

        marco_access = ctk.CTkFrame(
            derecha, fg_color=LISTA, corner_radius=9,
        )
        marco_access.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 7))
        marco_access.columnconfigure(0, weight=1)
        marco_access.rowconfigure(0, weight=1)
        tabla_access = ttk.Treeview(
            marco_access, columns=('material', 'talles', 'coinciden'),
            show='headings', selectmode='browse', height=8,
            style='Vinculo.Treeview',
        )
        for campo, titulo, ancho_col in (
            ('material', 'Material existente', 163),
            ('talles', 'Talles disponibles', 155),
            ('coinciden', 'En común', 86),
        ):
            anclaje = tk.CENTER if campo == 'coinciden' else tk.W
            tabla_access.heading(campo, text=titulo, anchor=anclaje)
            tabla_access.column(
                campo, width=ancho_col, minwidth=56,
                anchor=anclaje, stretch=(campo == 'talles'),
            )
        tabla_access.grid(row=0, column=0, sticky='nsew')
        scroll_access = ctk.CTkScrollbar(
            marco_access, orientation='vertical', command=tabla_access.yview,
            width=12, fg_color=LISTA, button_color='#4C5D76',
            button_hover_color='#6A809F',
        )
        scroll_access.grid(row=0, column=1, sticky='ns', padx=(2, 2))
        tabla_access.configure(yscrollcommand=scroll_access.set)


        # Los códigos nuevos que aparecen en el archivo nunca se pueden
        # seleccionar como "material anterior", para evitar doble procesamiento.
        codigos_excel = {
            (codigo_producto(f['cod_prod']), tuple(x.strip() for x in _material(f).split('/')))
            for f in self.filas if f['archivo'] != 'ACCESS (registro anterior)'
        }
        mapa_excel = {}
        mapa_access = {}

        def clave_elegida():
            ids = tabla_excel.selection()
            return mapa_excel.get(ids[0]) if ids else None

        def material_elegido():
            ids = tabla_access.selection()
            return mapa_access.get(ids[0]) if ids else None

        def repintar_excel(mantener=None):
            buscar = busqueda.get().strip().casefold()
            mantener = mantener or clave_elegida() or preferida
            tabla_excel.delete(*tabla_excel.get_children())
            mapa_excel.clear()
            for indice, (clave, talles) in enumerate(sorted(grupos.items())):
                texto = '{} {} {}'.format(clave[0], material_texto(clave[1]),
                                         material_texto(pendientes[clave]['anterior'])
                                         if clave in pendientes else '')
                if buscar and buscar not in texto.casefold():
                    continue
                iid = str(indice)
                mapa_excel[iid] = clave
                anterior = (material_texto(pendientes[clave]['anterior'])
                            if clave in pendientes else 'Sin vincular')
                tabla_excel.insert('', tk.END, iid=iid, values=(
                    clave[0], material_texto(clave[1]), len(talles), anterior),
                    tags=('vinculado',) if clave in pendientes else ())
                if clave == mantener:
                    tabla_excel.selection_set(iid)
                    tabla_excel.see(iid)
            if not tabla_excel.selection() and tabla_excel.get_children():
                tabla_excel.selection_set(tabla_excel.get_children()[0])
            contador.set('{} / {} materiales vinculados'.format(
                len(pendientes), len(grupos)))
            repintar_access()

        def repintar_access(_evento=None):
            tabla_access.delete(*tabla_access.get_children())
            mapa_access.clear()
            clave = clave_elegida()
            if not clave:
                return
            usados = {tuple(v['anterior']) for k, v in pendientes.items()
                      if k[0] == clave[0] and k != clave}
            disponibles = [op for op in self.candidatos.get(clave[0], [])
                            if tuple(op['material']) != clave[1]
                            and op['material'][0] != '022'
                            and tuple(op['material']) not in usados
                            and (clave[0], tuple(op['material'])) not in codigos_excel]
            # Priorizar alternativas con más talles coincidentes; no autoseleccionar.
            disponibles.sort(key=lambda op: (
                -len(grupos[clave] & set(op['talles'])),
                material_texto(op['material'])))
            anterior = pendientes.get(clave)
            for i, op in enumerate(disponibles):
                iid = str(i)
                mapa_access[iid] = op
                tabla_access.insert('', tk.END, iid=iid, values=(
                    material_texto(op['material']),
                    ', '.join(op['talles']),
                    len(grupos[clave] & set(op['talles']))))
                if anterior and tuple(op['material']) == tuple(anterior['anterior']):
                    tabla_access.selection_set(iid)
                    tabla_access.see(iid)
            baja.set(bool(anterior and anterior.get('baja_sobrantes')))

        def guardar_uno():
            clave, op = clave_elegida(), material_elegido()
            if not clave or not op:
                messagebox.showinfo('Elegí ambos materiales',
                    'Seleccioná un material del Excel y otro de la base de datos.', parent=dialogo)
                return
            extras = set(op['talles']) - grupos[clave]
            pendientes[clave] = {
                'producto': clave[0], 'nuevo': list(clave[1]),
                'anterior': list(op['material']),
                'baja_sobrantes': bool(baja.get() and extras),
            }
            repintar_excel(mantener=clave)
            # Facilita recorrer muchos materiales sin cerrar el diálogo.
            ids = tabla_excel.get_children()
            actual_id = next((iid for iid in ids if mapa_excel[iid] == clave), None)
            if actual_id in ids:
                pos = ids.index(actual_id)
                for iid in ids[pos+1:]:
                    if mapa_excel[iid] not in pendientes:
                        tabla_excel.selection_set(iid)
                        tabla_excel.see(iid)
                        repintar_access()
                        break

        def quitar_uno():
            clave = clave_elegida()
            if clave in pendientes:
                pendientes.pop(clave)
                repintar_excel(mantener=clave)

        def finalizar():
            elegidas = [pendientes[k] for k in sorted(pendientes)]
            anteriores = [originales[k] for k in sorted(originales)]
            if elegidas == anteriores:
                dialogo.destroy()
                return
            # Una sola relectura/validación para todas las correspondencias.
            dialogo.destroy()
            self.al_vincular(elegidas)

        tabla_excel.bind('<<TreeviewSelect>>', repintar_access)
        busqueda.trace_add('write', lambda *_: repintar_excel())

        # Acciones en una única barra, sin duplicar instrucciones visuales.
        pie = ctk.CTkFrame(base, fg_color='transparent')
        pie.pack(fill=tk.X, pady=(12, 0))
        ctk.CTkButton(
            pie, text='Vincular este material', command=guardar_uno,
            width=164, height=35, corner_radius=9,
            fg_color='#2C5F54', hover_color='#347564',
            text_color='#FFFFFF', font=('Segoe UI Semibold', 11),
        ).pack(side=tk.LEFT)
        _boton_secundario(
            pie, 'Quitar vínculo', quitar_uno, ancho=124,
        ).pack(side=tk.LEFT, padx=(9, 0))
        ctk.CTkButton(
            pie, text='Actualizar vista previa', command=finalizar,
            width=194, height=35, corner_radius=9,
            fg_color=AZUL_UI, hover_color=AZUL_HOVER,
            text_color='#FFFFFF', font=('Segoe UI Semibold', 11),
        ).pack(side=tk.RIGHT)
        _boton_secundario(
            pie, 'Cancelar', dialogo.destroy, ancho=105,
        ).pack(side=tk.RIGHT, padx=(0, 9))

        repintar_excel()
        dialogo.grab_set()
        dialogo.focus_set()

    def _pedir_aplicacion(self):
        """Pide una decisión breve sin repetir el detalle ya visible en pantalla.

        Sí:  inserta nuevos y actualiza todos los materiales diferentes.
        No:  inserta solamente nuevos; deja sin tocar los diferentes de la base de datos.
        Cancelar: permanece en la vista previa sin modificar ninguna MDB.

        El mensaje solo solicita autorización; el panel conserva los controles
        de integridad y vuelve a validar el plan antes de escribir.
        """
        if not self.permitir_aplicar or self.al_aplicar is None:
            return

        diferentes = self.resumen['REEMPLAZAR']
        codigos = self.resumen['CAMBIO_CODIGOS']
        bajas = self.resumen['BAJA_SOBRANTE']
        conservados = self.resumen['SOBRANTE'] + self.resumen['ORIGEN_CONSERVADO']
        anteriores_conservados = self.resumen['ORIGEN_CONSERVADO']
        nuevos = self.resumen['ALTA']

        if not diferentes and not codigos and not bajas:
            if nuevos:
                titulo = 'Confirmar carga de materiales nuevos'
                pregunta = ('Se agregarán {} materiales nuevos.\n'
                            'Los materiales existentes se conservarán.\n\n'
                            '¿Querés continuar?').format(nuevos)
            else:
                titulo = 'Finalizar hojas sin cambios'
                pregunta = ('Los materiales de las hojas elegidas ya coinciden con '
                            'la base de datos. No hace falta modificar registros.\n'
                            '{} materiales anteriores coexisten y se conservarán.\n\n'
                            '¿Querés marcarlas como procesadas y mover los archivos '
                            'que estén completos a la carpeta configurada?').format(anteriores_conservados)
            if messagebox.askyesno(titulo, pregunta, parent=self, icon='question'):
                self._enviar_decision(False)
            return

        mensaje = (
            'RESUMEN DE LA CARGA\n'
            '• {} cambios de códigos (material anterior → nuevo)\n'
            '• {} diferencias de cantidades u otros datos\n'
            '• {} materiales nuevos\n'
            '• {} talles sobrantes conservados\n'
            '• {} bajas de talles sobrantes solicitadas\n'
            '• {} materiales anteriores coexistentes se conservarán\n\n'
            'SÍ: aplicar cambios de códigos, diferencias, altas y bajas solicitadas.\n'
            'NO: cargar solo los nuevos y conservar todos los existentes.\n'
            'CANCELAR: volver a revisar sin realizar cambios.\n\n'
            '¿Querés continuar?'
        ).format(codigos, diferentes, nuevos, conservados, bajas, anteriores_conservados)

        # None = Cancelar; True = Sí; False = No.
        decision = messagebox.askyesnocancel(
            'Confirmar carga de estructuras',
            mensaje,
            parent=self,
            icon='warning',
            default='cancel',
        )
        if decision is True and bajas:
            if not messagebox.askyesno(
                'Última confirmación: bajas',
                'ATENCIÓN: autorizás la eliminación de {} registros de talles sobrantes en '
                'la base de datos. Los datos anteriores quedarán en auditoría.\n\n'
                '¿Confirmás también las bajas?'.format(bajas),
                parent=self, icon='warning', default='no',
            ):
                return
        if decision is not None:
            self._enviar_decision(decision)

    def _enviar_decision(self, autorizar):
        """Invoca el callback ya existente del panel sin cambiar su contrato."""
        aceptado = self.al_aplicar(autorizar)
        if aceptado:
            self.boton_aplicar.configure(state='disabled')
            self.destroy()

    def _abrir_csv(self):
        try:
            os.startfile(self.ruta)
        except Exception as exc:
            messagebox.showerror('Reporte CSV', str(exc), parent=self)


def mostrar_vista_previa(ventana_principal, ruta, al_aplicar=None,
                         permitir_aplicar=True, candidatos=None,
                         vinculaciones=None, al_vincular=None):
    """Punto de entrada que utiliza Panel_Importador.py, sin cambiar argumentos."""
    return VentanaVistaPrevia(
        ventana_principal, ruta,
        al_aplicar=al_aplicar,
        permitir_aplicar=permitir_aplicar,
        candidatos=candidatos, vinculaciones=vinculaciones,
        al_vincular=al_vincular,
    )
