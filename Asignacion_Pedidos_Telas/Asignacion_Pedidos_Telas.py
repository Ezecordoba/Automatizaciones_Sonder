import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
import win32api
import datos

FONDO, PANEL, CAB, TEXTO = '#151923', '#202737', '#273143', '#e6ecf6'
AZUL, VERDE, AMBAR = '#347ef4', '#7dd4b0', '#f0b453'
ctk.set_appearance_mode('dark')


def tabla(parent, titulos, ancho=110):
    marco = tk.Frame(parent, bg=PANEL)
    marco.pack(fill='both', expand=True, padx=6, pady=8)
    tree = ttk.Treeview(marco, columns=titulos, show='headings', selectmode='none')
    barra = ttk.Scrollbar(marco, command=tree.yview)
    barra.pack(side='right', fill='y')
    tree.configure(yscrollcommand=barra.set)
    tree.pack(fill='both', expand=True)
    for c in titulos:
        tree.heading(c, text=c)
        tree.column(c, anchor='center', width=ancho, minwidth=35)
    tree.tag_configure('si', background='#203e67')
    tree.tag_configure('previo', foreground=AMBAR)
    return tree


def etiqueta(parent, texto, lado='left', color=TEXTO, tam=14):
    lbl = ctk.CTkLabel(parent, text=texto, text_color=color, font=('Segoe UI', tam))
    lbl.pack(side=lado, padx=10, pady=5)
    return lbl


def boton(parent, texto, funcion, lado='right', principal=False):
    b = ctk.CTkButton(parent, text=texto, command=funcion, height=36,
                      fg_color=AZUL if principal else CAB, width=104)
    b.pack(side=lado, padx=7, pady=8, fill='x' if lado == 'bottom' else 'none')
    return b


def mostrar(v):
    return 'Sin pedido' if v is None or v == '' else str(v)


class Panel(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title('Asignación de pedidos a telas')
        self.geometry('1150x740')
        self.minsize(990, 570)
        self.configure(fg_color=FONDO)
        self.usuario = win32api.GetUserName()
        self.filas, self.marcadas, self.tipo = [], set(), 10
        estilo = ttk.Style(self)
        estilo.theme_use('clam')
        estilo.configure('Treeview', background=PANEL, fieldbackground=PANEL, foreground=TEXTO,
                         borderwidth=0, rowheight=29, font=('Segoe UI', 10))
        estilo.configure('Treeview.Heading', background=CAB, foreground=TEXTO,
                         font=('Segoe UI', 10, 'bold'), padding=5, relief='flat')
        estilo.map('Treeview.Heading', background=[('active', '#35445c')])
        cab = ctk.CTkFrame(self, fg_color=FONDO)
        cab.pack(fill='x', padx=12, pady=10)
        etiqueta(cab, ' S ', color='#91bcff', tam=26).configure(fg_color='#254778', corner_radius=8)
        etiqueta(cab, self.title(), tam=24)
        etiqueta(cab, self.usuario, 'right', VERDE)
        filtros = ctk.CTkFrame(self, fg_color=PANEL)
        filtros.pack(fill='x', padx=16)
        boton(filtros, 'Buscar', self.buscar, principal=True)
        boton(filtros, 'Limpiar', self.limpiar)
        self.entradas = []
        for campo in datos.CAMPOS[:3]:
            grupo = ctk.CTkFrame(filtros, fg_color=PANEL)
            grupo.pack(side='left', expand=True, fill='x', padx=10, pady=8)
            ctk.CTkLabel(grupo, text=campo, text_color='#aab7cc').pack(anchor='w')
            entrada = ctk.CTkEntry(grupo, placeholder_text='Todos', fg_color=FONDO)
            entrada.pack(fill='x')
            entrada.bind('<Return>', lambda e: self.buscar())
            self.entradas.append(entrada)
        boton(self, 'Ver auditoría', self.historial, 'bottom').pack(anchor='e', fill='none', padx=16)
        lateral = ctk.CTkFrame(self, width=285, fg_color=PANEL)
        lateral.pack(side='right', fill='y', padx=(0, 16), pady=12)
        lateral.pack_propagate(False)
        self.total = etiqueta(lateral, '', 'top', tam=17)
        self.aviso = etiqueta(lateral, '', 'top', AMBAR, 13)
        self.confirmar = boton(lateral, 'Asignar pedido', self.asignar, 'bottom', True)
        self.numero = tk.StringVar()
        ctk.CTkEntry(lateral, textvariable=self.numero, height=36, fg_color=FONDO).pack(
            side='bottom', fill='x', padx=8)
        etiqueta(lateral, 'Nuevo nº de pedido', 'bottom')
        self.detalle = tabla(lateral, ('Partida', 'Pedido actual'))
        centro = ctk.CTkFrame(self, fg_color=PANEL)
        centro.pack(fill='both', expand=True, padx=16, pady=12)
        linea = ctk.CTkFrame(centro, fg_color=PANEL)
        linea.pack(fill='x')
        etiqueta(linea, 'Partidas en stock')
        self.cantidad = etiqueta(linea, '', 'right', VERDE)
        self.stock = tabla(centro, datos.CAMPOS[:3] + ('Partida', 'Nº pedido actual', 'marcar'))
        self.stock.heading('marcar', command=self.todas)
        self.stock.bind('<ButtonRelease-1>', self.alternar, add='+')
        self.numero.trace_add('write', self.resumen)
        self.resumen()
        self.after(150, self.buscar)

    def limpiar(self):
        for entrada in self.entradas:
            entrada.delete(0, 'end')
        self.buscar()

    def buscar(self):
        self.stock.delete(*self.stock.get_children())
        self.marcadas.clear()
        self.filas = []
        try:
            self.filas, self.tipo = datos.buscar([e.get().strip() for e in self.entradas])
            for i, fila in enumerate(self.filas):
                self.stock.insert('', 'end', iid=str(i), values=(
                    *('' if v is None else v for v in fila[:4]), mostrar(fila[4]), '☐'))
        except Exception as exc:
            messagebox.showerror('No se pudo consultar el stock', str(exc))
        self.cantidad.configure(text=f'{len(self.filas)} resultados')
        self.resumen()

    def alternar(self, evento):
        item = self.stock.identify_row(evento.y)
        if item and self.stock.identify_region(evento.x, evento.y) == 'cell':
            self.marcadas.symmetric_difference_update([int(item)])
            self.pintar(int(item))
            self.resumen()

    def pintar(self, i):
        activo = i in self.marcadas
        self.stock.set(str(i), 'marcar', '☑' if activo else '☐')
        self.stock.item(str(i), tags=('si',) if activo else ())

    def todas(self):
        indices = set(range(len(self.filas)))
        self.marcadas = set() if self.marcadas == indices else indices
        for i in indices:
            self.pintar(i)
        self.resumen()

    def resumen(self, *_):
        n = len(self.marcadas)
        self.stock.heading('marcar', text='☐' if not n else '☑' if n == len(self.filas) else '⊟')
        self.total.configure(text='1 partida seleccionada' if n == 1 else f'{n} partidas seleccionadas')
        self.detalle.delete(*self.detalle.get_children())
        try:
            self.nuevo = datos.pedido(self.numero.get().strip(), self.tipo)
        except ValueError:
            self.nuevo = None
        self.cambios = []
        reemplazos = 0
        for i in sorted(self.marcadas):
            fila = self.filas[i]
            previo = fila[4] not in (None, '')
            self.detalle.insert('', 'end', values=(fila[3], mostrar(fila[4])),
                                tags=('previo',) if previo else ())
            if fila[4] != self.nuevo:
                self.cambios.append(fila)
                reemplazos += previo
        aviso = f'Pedidos a reemplazar: {reemplazos}' if reemplazos else ''
        if n and self.nuevo is None:
            aviso = 'Ingresá un número de pedido'
        elif n and not self.cambios:
            aviso = 'Las partidas ya tienen ese pedido'
        self.aviso.configure(text=aviso)
        self.reemplazos = reemplazos
        self.confirmar.configure(state='normal' if self.cambios and self.nuevo is not None else 'disabled')

    def asignar(self):
        texto = (f'¿Asignar el pedido {self.nuevo} a {len(self.cambios)} partida(s)?\n'
                 f'Pedidos existentes a reemplazar: {self.reemplazos}')
        if not messagebox.askyesno('Confirmar asignación', texto, default='no'):
            return
        try:
            datos.guardar(self.cambios, self.nuevo, self.usuario)
        except Exception as exc:
            messagebox.showerror('No se pudo confirmar la asignación', str(exc))
        else:
            messagebox.showinfo('Asignación', 'Cambios y auditoría guardados.')
            self.numero.set('')
        self.buscar()

    def historial(self):
        try:
            filas = datos.historial()
        except Exception as exc:
            messagebox.showerror('Auditoría', str(exc))
            return
        ventana = ctk.CTkToplevel(self)
        ventana.title('Auditoría de pedidos · Últimos 500 cambios')
        ventana.geometry('1120x520')
        ventana.transient(self)
        vista = tabla(ventana, datos.CAMPOS[:4] + ('Anterior', 'Nuevo', 'Fecha y hora', 'Usuario'))
        vista.column('Fecha y hora', width=175)
        for fila in filas:
            vista.insert('', 'end', values=tuple('' if v is None else str(v) for v in fila))


if __name__ == '__main__':
    Panel().mainloop()
