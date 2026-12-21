# -*- coding: utf-8 -*-
"""Paleta visual oscura sobre Tkinter/ttk puro (sin dependencias extra).

Compatible con la versión de Tk incluida en Python 3.8 de 32 bits.
No altera la lógica de lectura ni las transacciones de Access.
"""
from tkinter import ttk

FONDO = '#151923'
PANEL = '#202633'
PANEL_SEC = '#293242'
TEXTO = '#e6ecf6'
SUAVE = '#a9b5c7'
AZUL = '#3b82f6'
AZUL_HOVER = '#2563eb'
VERDE = '#58c09b'
AMARILLO = '#f0b453'
ROJO = '#fa8080'
BORDE = '#344155'


def aplicar_tema(raiz):
    """Prepara widgets ttk dark y mantiene nítidos los botones principales."""
    # CTk utiliza fg_color; las otras ventanas siguen usando tkinter.Tk.
    if hasattr(raiz, '_fg_color'):
        raiz.configure(fg_color=FONDO)
    else:
        raiz.configure(bg=FONDO)
    estilo = ttk.Style(raiz)
    estilo.theme_use('clam')
    estilo.configure('.', font=('Segoe UI', 10), background=FONDO, foreground=TEXTO)
    estilo.configure('TFrame', background=FONDO)
    estilo.configure('Card.TFrame', background=PANEL)
    estilo.configure('TLabel', background=FONDO, foreground=TEXTO)
    estilo.configure('Card.TLabel', background=PANEL, foreground=TEXTO)
    estilo.configure('Muted.TLabel', foreground=SUAVE)
    estilo.configure('CardMuted.TLabel', background=PANEL, foreground=SUAVE)
    estilo.configure('Title.TLabel', font=('Segoe UI Semibold', 17), foreground=TEXTO)
    estilo.configure('Section.TLabel', font=('Segoe UI Semibold', 11))
    estilo.configure('Badge.TLabel', background=PANEL_SEC, foreground=SUAVE,
                     padding=(10, 5), font=('Segoe UI', 9))
    estilo.configure('TButton', padding=(13, 8), background=PANEL_SEC,
                     foreground=TEXTO, borderwidth=0, focuscolor=PANEL_SEC)
    estilo.map('TButton', background=[('active', BORDE), ('disabled', PANEL)],
               foreground=[('disabled', SUAVE)])
    estilo.configure('Accent.TButton', background=AZUL, foreground='#ffffff',
                     padding=(16, 9), font=('Segoe UI Semibold', 10))
    estilo.map('Accent.TButton', background=[('active', AZUL_HOVER),
                                              ('disabled', PANEL_SEC)],
               foreground=[('disabled', SUAVE)])
    estilo.configure('Danger.TButton', background='#7e353b', foreground='#ffffff',
                     padding=(12, 8))
    estilo.map('Danger.TButton', background=[('active', '#a33e44')])
    estilo.configure('TEntry', fieldbackground=PANEL_SEC, foreground=TEXTO,
                     insertcolor=TEXTO, bordercolor=BORDE, lightcolor=BORDE)
    estilo.configure(
        'TCombobox',
        fieldbackground=PANEL_SEC,
        background=PANEL_SEC,
        foreground=TEXTO,
        arrowcolor=TEXTO,
        bordercolor=BORDE,
        lightcolor=BORDE,
        darkcolor=BORDE,
        borderwidth=1,
        relief='flat',
        padding=2
    )

    estilo.map(
        'TCombobox',
        fieldbackground=[('readonly', PANEL_SEC)],
        foreground=[('readonly', TEXTO)],
        bordercolor=[('focus', AZUL), ('!focus', BORDE)],
        lightcolor=[('focus', AZUL), ('!focus', BORDE)],
        darkcolor=[('focus', AZUL), ('!focus', BORDE)]
    )
    estilo.configure('TCheckbutton', background=FONDO, foreground=TEXTO,
                     focuscolor=FONDO, borderwidth=0)
    estilo.map('TCheckbutton', background=[('active', FONDO)],
               foreground=[('active', TEXTO)])
    estilo.configure('Detalle.Treeview', rowheight=30, background=PANEL,
                     fieldbackground=PANEL, foreground=TEXTO)
    estilo.configure('Detalle.Treeview.Heading', background=PANEL_SEC,
                     foreground=TEXTO, font=('Segoe UI Semibold', 9),
                     relief='flat', padding=(7, 7))
    estilo.configure('TProgressbar', background=AZUL, troughcolor=PANEL_SEC,
                     bordercolor=PANEL_SEC, lightcolor=AZUL, darkcolor=AZUL)
    estilo.configure(
        'Treeview',
        background=PANEL,
        fieldbackground=PANEL,
        foreground=TEXTO,
        borderwidth=0,
        relief='flat',
        bordercolor=PANEL,
        lightcolor=PANEL,
        darkcolor=PANEL,
        rowheight=29
    )
    # El tema 'clam' conserva un marco claro aunque borderwidth=0.
    # Al retirar Treeview.field del layout se evita el borde nativo.
    estilo.layout(
        'Treeview',
        [('Treeview.padding', {
            'sticky': 'nswe',
            'children': [('Treeview.treearea', {'sticky': 'nswe'})],
        })],
    )
    estilo.configure('Treeview.Heading', background=PANEL_SEC, foreground=TEXTO,
                     relief='flat', padding=(7, 7), font=('Segoe UI Semibold', 9))
    estilo.map('Treeview', background=[('selected', '#29497a')],
               foreground=[('selected', '#ffffff')])
    estilo.map('Treeview.Heading', background=[('active', BORDE)])
    # Barras de desplazamiento sin las franjas blancas de clam en Windows.
    for orientacion in ('Vertical', 'Horizontal'):
        nombre = orientacion + '.TScrollbar'
        estilo.configure(
            nombre, background=PANEL_SEC, troughcolor=PANEL,
            bordercolor=PANEL, lightcolor=PANEL_SEC, darkcolor=PANEL_SEC,
            arrowcolor=SUAVE, relief='flat', borderwidth=0, arrowsize=12,
        )
        estilo.map(nombre, background=[('active', BORDE)],
                   arrowcolor=[('active', TEXTO)])
    return estilo
